"""Inventory fields separately from model verbs. A new command hidden in a form needs a review."""

from collections import defaultdict

from ...tools.admin.bridge.exposure import PRIVATE_LOGS, is_exposed, is_source_field
from ...tools.admin.bridge.form_only import is_model_field, is_settable
from ...tools.admin.records.admin_filters import INTERACTIVE, RELATED, allowed, filter_classes
from ...tools.admin.records.search_fields import safe_search_fields
from ...tools.admin.related.uploads import is_upload
from ...tools.admin.related.visibility import visible_columns
from ..adapters.forms import AI_LIMITS, FORMS
from ..adapters.members import CONTACTS
from ..protected.records import COLUMNS, columns, search_fields
from ..site.configuration import CONFIG, SCOPES
from .registry import Entry

FIELDS = {
    ("authn.Member", "password"): "Admin/identity",
    ("authn.Member", "password1"): "Admin/identity",
    ("authn.Member", "password2"): "Admin/identity",
    ("authn.Member", "usable_password"): "Admin/identity",
    ("authn.Member", "is_staff"): "member.access",
    ("core.SiteMaintenanceControl", "bypass_password"): "Admin/credentials",
    ("core.SiteMaintenanceControl", "clear_bypass_password"): "site.clear_bypass",
}
# These forms contain a credential or specify where the associated password is sent.
CREDENTIAL_FIELDS = {
    "core.AWSCredentialConfig": "credentials_secret_arn",
    "core.SMTPProviderConfig": "username password host port use_tls use_ssl",
    "core.GmailAccessAccount": "gmail_username gmail_password imap_host smtp_host smtp_port",
    "core.GoogleCredentialConfig": "credentials_file credentials_json",
    "core.SendVerificationConfig": "hmac_secret hmac_key_secret hmac_secret_previous hmac_key_secret_previous",
}


def field_path(model, verb, name, default):
    label = model._meta.label
    if (label, name) in FIELDS:
        return FIELDS[label, name]
    if name in CREDENTIAL_FIELDS.get(label, "").split():
        return "Admin/credentials"
    if label in CONFIG:
        return default if name in CONFIG[label].split() else ""
    if is_source_field(model, name):
        return "schedule.add" if verb == "add" else "schedule.source"
    if label == "event.EventRegistration" and name == "send_ticket_email":
        return "tickets.create_and_send" if verb == "add" else "tickets.save_and_send"
    if label == "token_blacklist.BlacklistedToken" and name == "token":
        return default
    if label == "cms.CMSPage" and name == "keep_previous_url_as_redirect":
        return "cms_update_page"
    if label in FORMS and is_model_field(model, name):
        limit = label == "system_intelligence.SystemIntelligenceConfig" and name in AI_LIMITS
        return default if limit or is_settable(model, name) else ""
    return default if is_settable(model, name) or is_upload(model, name) else ""


def controls(ma, request, verb, path):
    model = ma.model
    label = model._meta.label
    # Use the actual change form for variant fields (staff role, profile image, activation switches).
    # A submission's form grant needs a real parent. Its review fields are also declared on the unbound form.
    obj = model() if verb == "change" and label != "dynamic_forms.DynamicFormResponse" else None
    if label == "dynamic_forms.DynamicForm" and verb == "change":
        from apps.dynamic_forms.admin.form_admin.admin import ACCESS_FIELDS, LIVE_FIELDS, SETTINGS_FIELDS

        names = [
            "title",
            "slug",
            "description",
            *ACCESS_FIELDS,
            *LIVE_FIELDS,
            *SETTINGS_FIELDS,
            "items",
            "draft_revision",
        ]
        yield Entry("change form", label, ", ".join(sorted(names)), path)
        return
    cls = ma.get_form(request, obj, change=verb == "change")
    groups = defaultdict(list)
    for key, field in cls.base_fields.items():
        if not field.disabled:
            groups[field_path(model, verb, key, path)].append(key)
    for target, names in groups.items():
        yield Entry(verb + " form", label, ", ".join(sorted(names)), target)


def inline_controls(label, inline, cls, path):
    """A new form-only control or protected column requires a reviewed implementation."""
    model = inline.model
    reviewed = CONTACTS if label == "authn.Member" else SCOPES.get(label)
    groups = defaultdict(list)
    for name, field in cls.form.base_fields.items():
        if field.disabled or name in (cls.fk.name, model._meta.pk.name):
            continue
        supported = is_settable(model, name) and (not reviewed or name in reviewed.get(model._meta.label, ()))
        groups[path if supported else ""].append(name)
    for target, names in groups.items():
        yield Entry("inline form", label, model._meta.label + " (" + ", ".join(sorted(names)) + ")", target)


def sidebar(ma, request):
    model = ma.model
    label = model._meta.label
    usable = dict(allowed(ma, request))
    for cls in filter_classes(ma, request):
        key = cls.parameter_name
        target = ""
        if (label, key) in INTERACTIVE:
            target = "Admin/roles"
        elif key in usable:
            if label in COLUMNS:
                target = label + ".records"
            elif is_exposed(model):
                target = "search_records"
        yield Entry("sidebar filter", label, key, target)


# Searching a hidden field could reveal it a character at a time. Review new exclusions individually.
PRIVATE_SEARCH = {
    "core.BackgroundJob": "dedupe_key last_error",
    "admin.LogEntry": "change_message object_repr",
    "core.AWSCredentialConfig": "credentials_secret_arn",
    "core.SMTPProviderConfig": "host username",
    "core.GmailAccessAccount": "gmail_username imap_host",
    "core.MicrosoftGraphAccessCheck": "certificate_sha1",
    "authn.MemberImportBatch": "file_sha256",
    "system_intelligence.AssistantConversationLog": "ip_hash session_id",
    "cms.PageView": "session_key",
    "cms.CMSAsset": "file",
    "helpdesk.IngestRecord": "internet_message_id",
    "mcp_server.McpApproval": "reason",
    "mcp_server.McpCallLog": "error_message",
    "mcp_server.McpConnection": "owner__contact_emails__email_address",
    "token_blacklist.OutstandingToken": "jti",
    "token_blacklist.BlacklistedToken": "token__jti token__user__id",
}


def list_controls(ma, request):
    model = ma.model
    label = model._meta.label
    if label == "cms.CMSPage":
        path, keys, search = "cms_list_pages", {"status"}, {"slug", "route", "title"}
    elif label in COLUMNS:
        path, keys, search = label + ".records", set(columns(model)), set(search_fields(ma, request))
    else:
        path = "search_records" if is_exposed(model) else ""
        keys = visible_columns(ma, request)
        search = set(safe_search_fields(model, ma, request))
    yield from field_filters(ma, request, label, path, keys)
    groups = defaultdict(list)
    for name in ma.get_search_fields(request):
        target = path if name in search else ""
        if label in PRIVATE_LOGS:
            target = "Admin/assistant-logs"
        elif name in PRIVATE_SEARCH.get(label, "").split():
            target = "Admin/private-search"
        if label == "cms.CMSEmbedWidget" and name in {"page__route", "page__title"}:
            target = "cms_list_pages, search_records"
        groups[target].append(name)
    for target, fields in groups.items():
        yield Entry("search", label, ", ".join(sorted(fields)), target)


def field_filters(ma, request, label, path, keys):
    for entry in ma.get_list_filter(request):
        key = entry[0] if isinstance(entry, (list, tuple)) else entry
        if not isinstance(key, str):
            continue
        if label in PRIVATE_LOGS:
            target = "Admin/assistant-logs"
        elif (label, key) == ("mcp_server.McpCallLog", "actor"):
            target = "Admin/control"
        elif (label, key) in RELATED:
            target = path if key in dict(allowed(ma, request)) else ""
        else:
            target = path if {key, key + "_id"} & keys else ""
        yield Entry("field filter", label, key, target)
