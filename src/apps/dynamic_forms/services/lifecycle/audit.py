"""Write the dynamic forms audit trail (``DynamicFormAuditEvent``).

``details`` must hold ids, counts and field names only. The actor is snapshotted as "Name (id prefix)" so the row
stays meaningful after the member is deleted; email addresses are never recorded.
"""

import json

from django.core.serializers.json import DjangoJSONEncoder

from ...constants import AuditAction

OPERATOR_LABEL = "Operator (management command)"


def actor_label(actor) -> str:
    if actor is None or getattr(actor, "pk", None) is None:
        return OPERATOR_LABEL
    name = " ".join(str(actor.get_full_name() or "").split())
    prefix = str(actor.pk)[:8]
    label = f"{name} ({prefix})" if name else f"Member {prefix}"
    return label[:200]


def _json_details(details) -> dict:
    if not details:
        return {}
    if not isinstance(details, dict):
        raise ValueError("Audit details must be a dict.")
    return json.loads(json.dumps(details, cls=DjangoJSONEncoder))


def record(action, *, actor=None, form=None, target_ref=None, details=None):
    """Append one audit event and return it. ``action`` must be an ``AuditAction`` value."""
    from apps.dynamic_forms.models import DynamicFormAuditEvent

    if action not in AuditAction.values:
        raise ValueError(f"Unknown audit action: {action!r}")
    return DynamicFormAuditEvent.objects.create(
        action=action,
        actor=actor if getattr(actor, "pk", None) is not None else None,
        actor_label=actor_label(actor),
        form=form if getattr(form, "pk", None) is not None else None,
        form_ref=getattr(form, "pk", None),
        target_ref=target_ref,
        details=_json_details(details),
    )
