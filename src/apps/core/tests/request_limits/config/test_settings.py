"""REQUEST_RATE_LIMITS: the seeds, the env overrides deep-merged into them, the validation at import, and the
on/off switch per environment."""

import copy
import json

from django.conf import settings
from django.test import SimpleTestCase

from config.settings.base.integrations import request_limits as limits_settings
from config.settings.base.integrations.request_limits.validation import load_request_limits

DEFAULTS = limits_settings.DEFAULTS


def load(overrides):
    return load_request_limits(DEFAULTS, json.dumps(overrides))


def broken(mutate):
    config = copy.deepcopy(settings.REQUEST_RATE_LIMITS)
    mutate(config)
    return config


# A sample route scope for the per-key validation cases.
SCOPE = "scopes.member-read"


def _scope(config):
    return config["scopes"]["member-read"]


class DefaultsTests(SimpleTestCase):
    def test_settings_carry_the_validated_defaults(self):
        self.assertEqual(settings.REQUEST_RATE_LIMITS, load_request_limits(DEFAULTS))
        self.assertEqual(limits_settings.__all__, ["REQUEST_RATE_LIMITS", "REQUEST_RATE_LIMITS_ENABLED"])

    def test_smart_is_on_for_every_scope_and_every_tier_is_used(self):
        scopes = settings.REQUEST_RATE_LIMITS["scopes"]
        self.assertTrue(all(spec["smart_enabled"] for spec in scopes.values()))
        self.assertEqual({spec["tier"] for spec in scopes.values()}, {"p0", "p1", "p2", "p3"})

    def test_user_initiated_auth_and_code_flows_are_p0_and_never_keyed_on_the_ip(self):
        scopes = settings.REQUEST_RATE_LIMITS["scopes"]
        for name in ("auth-sign-in", "auth-code-send", "auth-code-verify", "auth-email-link", "auth-challenge"):
            with self.subTest(scope=name):
                self.assertEqual(scopes[name]["tier"], "p0")
                self.assertNotEqual(scopes[name]["identity"], "ip")
                self.assertIsNotNone(scopes[name]["global_cap"])

    def test_scopes_smart_must_never_tighten_are_fixed(self):
        scopes = settings.REQUEST_RATE_LIMITS["scopes"]
        for name in ("auth-token-refresh", "auth-session", "checkin-scan", "webhook-ses", "checkin-status"):
            with self.subTest(scope=name):
                self.assertTrue(scopes[name]["fixed"])

    def test_todays_rates_seed_the_scopes_that_had_one(self):
        scopes = settings.REQUEST_RATE_LIMITS["scopes"]
        # The SES scope is a flood ceiling above the view's own 600/min per sender (m1): a campaign's events
        # arrive from few SNS addresses, and the route limit is divided between processes.
        self.assertEqual((scopes["webhook-ses"]["requests"], scopes["webhook-ses"]["period_seconds"]), (3_000, 60))
        self.assertEqual(scopes["auth-code-verify"]["requests"], 60)
        self.assertEqual(scopes["public-read"]["requests"], 3_000)

    def test_tier_defaults(self):
        tiers = settings.REQUEST_RATE_LIMITS["tiers"]
        self.assertEqual(
            [(tiers[t]["decrease_factor"], tiers[t]["admission_share"]) for t in ("p1", "p2", "p3")],
            [(0.85, 0.9), (0.7, 0.7), (0.5, 0.5)],
        )
        self.assertEqual(settings.REQUEST_RATE_LIMITS["admission"]["p0_reserved_slots"], 2)

    def test_retry_after_is_exposed_to_the_browser(self):
        self.assertIn("Retry-After", settings.CORS_EXPOSE_HEADERS)


INVALID = {
    "top level": (lambda c: c.pop("abuse"), "(top level) must have exactly the sections"),
    "scopes not object": (lambda c: c.update(scopes=[]), "scopes must be an object"),
    "no scopes": (lambda c: c.update(scopes={}), "scopes must define at least one scope"),
    "scope key": (lambda c: c["scopes"].update({"Bad Key": _scope(c)}), "scopes.Bad Key must be a lower-case"),
    "scope keys": (lambda c: _scope(c).pop("label"), f"{SCOPE} must have exactly the keys"),
    "scope object": (lambda c: c["scopes"].update({"member-read": []}), f"{SCOPE} must be an object"),
    "label": (lambda c: _scope(c).update(label=" "), f"{SCOPE}.label must be non-empty text"),
    "description": (lambda c: _scope(c).update(description=3), f"{SCOPE}.description must be text"),
    "tier": (lambda c: _scope(c).update(tier="p9"), f"{SCOPE}.tier must be one of"),
    "identity": (lambda c: _scope(c).update(identity="cookie"), f"{SCOPE}.identity must be one of"),
    "requests": (lambda c: _scope(c).update(requests=0), f"{SCOPE}.requests must be a whole number"),
    "bool requests": (lambda c: _scope(c).update(requests=True), f"{SCOPE}.requests must be a whole"),
    "period": (lambda c: _scope(c).update(period_seconds=86_401), f"{SCOPE}.period_seconds must be"),
    "flag": (lambda c: _scope(c).update(fixed="yes"), f"{SCOPE}.fixed must be true or false"),
    "floor": (lambda c: _scope(c).update(smart_floor=0), f"{SCOPE}.smart_floor must be a share"),
    "cap": (lambda c: _scope(c).update(global_cap=-1), f"{SCOPE}.global_cap must be a whole number"),
    "ceiling": (lambda c: _scope(c).update(identity_ceiling=10), f"{SCOPE}.requests must not be above"),
    "routes not object": (lambda c: c.update(routes=[]), "routes must be an object"),
    "route scope": (lambda c: c["routes"].update(x="nope"), "routes.x must name a scope"),
    "route empty map": (lambda c: c["routes"].update(x={}), "routes.x must name at least one method"),
    "route method": (lambda c: c["routes"].update(x={"get": "member-read"}), "routes.x.get must be an upper-case"),
    "route map scope": (lambda c: c["routes"].update(x={"GET": "nope"}), "routes.x.GET must name a scope"),
    "exempt reason": (lambda c: c["exempt"].update(x=""), "exempt.x must be non-empty text"),
    "exempt and routed": (
        lambda c: c["exempt"].update({"admin:search": "why"}),
        "exempt.admin:search is also in routes",
    ),
    "tier order": (lambda c: c.update(tiers=dict(reversed(c["tiers"].items()))), "tiers must list exactly the tiers"),
    "p0 keys": (lambda c: c["tiers"]["p0"].update(floor=1), "tiers.p0 must have exactly the keys label"),
    "tier keys": (lambda c: c["tiers"]["p1"].pop("floor"), "tiers.p1 must have exactly the keys"),
    "decrease": (lambda c: c["tiers"]["p3"].update(decrease_factor=1), "tiers.p3.decrease_factor must be a share"),
    "share order": (lambda c: c["tiers"]["p3"].update(admission_share=0.95), "admission_share must not grow"),
    "controller keys": (lambda c: c["controller"].pop("min_requests"), "controller must have exactly the keys"),
    "window": (lambda c: c["controller"].update(window_seconds=0), "controller.window_seconds must be a number"),
    "hold": (lambda c: c["controller"].update(recovery_hold_seconds=-1), "controller.recovery_hold_seconds must"),
    "latency": (lambda c: c["controller"].update(latency_healthy_ms=0), "controller.latency_healthy_ms must be"),
    "latency order": (
        lambda c: c["controller"].update(latency_healthy_ms=5_000),
        "controller.latency_healthy_ms must be below latency_overload_ms",
    ),
    "error order": (
        lambda c: c["controller"].update(error_healthy_share=0.5),
        "controller.error_healthy_share must be below error_overload_share",
    ),
    "inflight": (lambda c: c["controller"].update(inflight_overload_share=2), "inflight_overload_share must be a"),
    "slots": (lambda c: c["admission"].update(concurrency_limit=0), "admission.concurrency_limit must be a whole"),
    "reserve": (lambda c: c["admission"].update(p0_reserved_slots=0), "admission.p0_reserved_slots must be a whole"),
    "reserve size": (lambda c: c["admission"].update(p0_reserved_slots=20), "must be below concurrency_limit"),
    "retry": (lambda c: c["admission"].update(retry_after_seconds=0), "admission.retry_after_seconds must be"),
    "strikes": (lambda c: c["abuse"].update(strikes_to_block=0), "abuse.strikes_to_block must be a whole"),
    "block order": (lambda c: c["abuse"].update(block_base_seconds=1_000), "abuse.block_base_seconds must not be"),
    "mode": (lambda c: c["store"].update(mode="redis"), "store.mode must be one of"),
    "backends": (lambda c: c["store"].update(shared_backends=()), "store.shared_backends must be a non-empty"),
    "heartbeat": (lambda c: c["store"].update(heartbeat_seconds=90), "store.heartbeat_seconds must be below"),
    "prune": (lambda c: c["store"].update(process_prune_seconds=60), "store.process_prune_seconds must not be"),
    "refusal history": (
        lambda c: c["store"].update(refusal_history_minutes=0),
        "store.refusal_history_minutes must be a whole number between 1 and 120",
    ),
    "refusal history size": (
        lambda c: c["store"].update(refusal_history_minutes=121),
        "store.refusal_history_minutes must be a whole number between 1 and 120",
    ),
    "prefix": (lambda c: c["fallback"].update(admin_prefix="admin"), "fallback.admin_prefix must be a path"),
    "fallback keys": (lambda c: c["fallback"].update(bogus="member-read"), "fallback must have exactly"),
    "fallback scope": (lambda c: c["fallback"].update(admin="nope"), "fallback.admin must name a route scope"),
    "fallback view scope": (
        lambda c: c["fallback"].update(unproven="view-code-verify"),
        "fallback.unproven must name a route scope",
    ),
    "scope not an object": (lambda c: c["scopes"].update(x=[]), "scopes.x must be an object"),
    "view scope parent": (
        lambda c: c["scopes"]["view-code-verify"].update(parent="nope"),
        "scopes.view-code-verify.parent must name a route scope",
    ),
    "view scope parent is a view scope": (
        lambda c: c["scopes"]["view-code-verify"].update(parent="view-ai-search"),
        "scopes.view-code-verify.parent must name a route scope",
    ),
    "view scope parent type": (
        lambda c: c["scopes"]["view-code-verify"].update(parent={"a": 1}),
        "scopes.view-code-verify.parent must name a route scope",
    ),
    "view scope without parent": (
        lambda c: c["scopes"]["view-code-verify"].pop("parent"),
        "scopes.view-code-verify.parent must name a route scope",
    ),
    "parent on a route scope": (
        lambda c: c["scopes"]["public-read"].update(parent="ai"),
        'scopes.public-read.parent is only for a per-view limit (identity "view")',
    ),
    "view scope aggregate": (
        lambda c: c["scopes"]["view-ai-search"].update(global_cap=5),
        "scopes.view-ai-search.global_cap must be null",
    ),
    "route to a view scope": (
        lambda c: c["routes"].update(x="view-ai-search"),
        "routes.x names a per-view limit",
    ),
}
