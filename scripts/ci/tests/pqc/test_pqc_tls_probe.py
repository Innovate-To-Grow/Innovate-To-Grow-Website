"""The scheduled post-quantum TLS probe: output parsing, alert decision and workflow shape (alert, never fail)."""

import unittest

import yaml

from scripts.pqc import probe_tls
from scripts.pqc.probe_tls import Handshake, Probe, parse_handshake

from ..workflow.ci_workflow import REPOSITORY_ROOT

PROBE_WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "pqc-tls-probe.yml"

# Real `openssl s_client -brief` output (OpenSSL 3.5), trimmed to the lines the parser reads.
HYBRID = """CONNECTION ESTABLISHED
Protocol version: TLSv1.3
Ciphersuite: TLS_AES_128_GCM_SHA256
Verification: OK
Negotiated TLS1.3 group: X25519MLKEM768
DONE"""
TLS13_CLASSICAL = """CONNECTION ESTABLISHED
Protocol version: TLSv1.3
Verification: OK
Peer Temp Key: X25519, 253 bits
DONE"""
TLS12_P256 = """CONNECTION ESTABLISHED
Protocol version: TLSv1.2
Ciphersuite: ECDHE-RSA-AES128-GCM-SHA256
Verification: OK
Peer Temp Key: ECDH, prime256v1, 256 bits
DONE"""
UNVERIFIED = HYBRID.replace("Verification: OK", "Verification error: certificate has expired")
FAILED = "Connecting to 192.0.2.1\nerror:0A000410:SSL routines::ssl/tls alert handshake failure"


class ParseHandshakeTests(unittest.TestCase):
    def test_hybrid_tls13(self):
        self.assertEqual(parse_handshake(HYBRID), Handshake("TLSv1.3", "X25519MLKEM768", True))

    def test_classical_tls13(self):
        self.assertEqual(parse_handshake(TLS13_CLASSICAL), Handshake("TLSv1.3", "X25519", True))

    def test_tls12_ecdh_curve(self):
        self.assertEqual(parse_handshake(TLS12_P256), Handshake("TLSv1.2", "prime256v1", True))

    def test_unverified_certificate(self):
        self.assertFalse(parse_handshake(UNVERIFIED).verified)

    def test_no_connection(self):
        self.assertEqual(parse_handshake(FAILED), Handshake("none", "none", False))
        self.assertEqual(parse_handshake("timed out"), Handshake("none", "none", False))


class ProbeDecisionTests(unittest.TestCase):
    def _probe(self, default: str, classical: str) -> Probe:
        return Probe("h.example", parse_handshake(default), parse_handshake(classical))

    def test_ok_needs_hybrid_a_verified_certificate_and_a_classical_fallback(self):
        self.assertTrue(self._probe(HYBRID, TLS13_CLASSICAL).ok)
        self.assertFalse(self._probe(TLS12_P256, TLS12_P256).ok)
        self.assertFalse(self._probe(UNVERIFIED, TLS13_CLASSICAL).ok)
        self.assertFalse(self._probe(HYBRID, FAILED).ok)

    def test_summary_and_description_flag_the_mismatch(self):
        good, bad = self._probe(HYBRID, TLS13_CLASSICAL), self._probe(TLS12_P256, TLS12_P256)
        table = probe_tls.summary_markdown([good, bad])
        self.assertIn("| h.example | TLSv1.3 | X25519MLKEM768 | verified | TLSv1.3 X25519 | OK |", table)
        self.assertIn("**expected X25519MLKEM768**", table)
        self.assertEqual(
            probe_tls.describe(bad),
            "h.example: protocol=TLSv1.2 group=prime256v1 certificate=verified classical_only_client=TLSv1.2/prime256v1",
        )


class ProbeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = yaml.safe_load(PROBE_WORKFLOW.read_text())
        cls.steps = cls.workflow["jobs"]["probe"]["steps"]

    def test_runs_on_a_schedule_and_on_demand_only(self):
        triggers = self.workflow[True]  # PyYAML reads the bare key `on` as True
        self.assertEqual(set(triggers), {"schedule", "workflow_dispatch"})

    def test_minimal_permissions(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read", "issues": "write"})

    def test_a_mismatch_alerts_instead_of_failing(self):
        probe_step = next(step for step in self.steps if step.get("id") == "probe")
        alert_step = next(step for step in self.steps if step["name"] == "Raise or clear the alert")
        self.assertTrue(probe_step["continue-on-error"])
        self.assertEqual(alert_step["if"], "always()")
        self.assertIn("gh issue create", alert_step["run"])
        self.assertIn("gh issue close", alert_step["run"])
        self.assertNotIn("exit 1", alert_step["run"])

    def test_probe_uses_an_openssl_that_can_offer_ml_kem(self):
        probe_step = next(step for step in self.steps if step.get("id") == "probe")
        self.assertIn("debian:trixie-slim", probe_step["run"])


class ProbeHostsTests(unittest.TestCase):
    def test_every_public_host_on_the_shared_load_balancer_is_probed(self):
        self.assertEqual(
            probe_tls.DEFAULT_HOSTS, ("i2g.ucmerced.edu", "api.i2g.ucmerced.edu", "archive.i2g.ucmerced.edu")
        )
