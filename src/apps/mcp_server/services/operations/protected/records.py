"""Only these reviewed columns of protected models may leave Admin. Never use __str__ on a protected row."""

from django.core.exceptions import FieldDoesNotExist

from ...tools.admin.bridge.serialize import admin_url
from ...tools.admin.records.admin_filters import ADMIN_FILTERS, apply_filters
from ...tools.admin.records.query import parse_ordering, validate_filters
from ...tools.admin.records.search_fields import safe_search_admin
from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import PK, Plan, register_operation
from .connections import CONNECTION_MODEL, owner_and_client

# Column names are model attributes, never ORM lookups. Only row identifiers of relations are emitted.
COLUMNS = {
    # Never expose bearer material, approval bodies, arguments, results or IPs.
    CONNECTION_MODEL: "name owner client_name access_level allow_delivery allow_sheet_sync expires_at revoked_at last_used_at",
    "mcp_server.McpApproval": "connection tool status expires_at decided_at used_at request_call execution_call",
    "mcp_server.McpCallLog": "connection actor tool access status reversibility duration_ms rolled_back_at",
    "admin.LogEntry": "action_time user content_type object_id action_flag",
    "authn.MemberImportBatch": "created_by status mode file_name file_size row_count expires_at applied_at applied_by sheet_name values_purged_at",
    "authn.MemberSheetSyncConfig": "is_enabled auto_sync_enabled google_sheet_id worksheet_gid synced_at sync_count",
    "core.AWSCredentialConfig": "name is_active default_region",
    "core.BackgroundJob": "kind status priority attempts max_attempts available_at claimed_at completed_at can_retry_after_claim provider_call_started_at",
    "core.GmailAccessAccount": "name is_active show_in_inbox reply_enabled",
    "core.GmailApiProviderConfig": "name is_active service_account_email key_installed_at access_checked_at credential_mail max_recipients_per_message max_message_bytes",
    "core.GoogleCredentialConfig": "name is_active",
    "core.MicrosoftGraphAccessCheck": "config source run_by complete mailbox_restriction_passed roles_within_approval verdict deny_mailbox permission_exception_reference",
    "core.MicrosoftGraphProviderConfig": "name is_active mailbox message_trace_enabled tenant_id client_id max_recipients_per_message messages_per_minute_limit recipients_per_day_limit external_recipients_per_hour_limit internal_recipients_per_hour_limit access_check_deny_mailbox permission_exception_reference",
    "core.SMTPProviderConfig": "name is_active use_tls use_ssl timeout",
    "core.SendVerificationConfig": "name is_active mode key_version algorithm cost challenge_ttl_seconds destination_hourly_limit destination_cooldown_seconds sms_daily_limit",
    "dynamic_forms.DynamicForm": "slug title description access_mode allowed_email_domains lifecycle_state draft_revision published_version opens_at closes_at closed_at archived_at max_responses allow_standalone_page closed_message first_published_at",
    "dynamic_forms.DynamicFormAuditEvent": "form form_ref actor actor_label action target_ref",
    "dynamic_forms.DynamicFormExport": "form requested_by format scope status processed total started_at completed_at expires_at filename size",
    "dynamic_forms.DynamicFormResponse": "form version status number submitted_at member respondent_label reviewed internal_notes reviewed_at reviewed_by",
    "helpdesk.HelpdeskSettings": "enabled shadow_mode send_acknowledgement auto_close_resolved_days pause_while_campaign_sending ingest_batch_size "
    "acknowledgement_text attachment_max_bytes attachment_retention_days automated_retention_days backfill_age_hours "
    "blocked_extensions body_html_max_chars body_text_max_chars bulk_bcl_threshold closed_body_retention_days "
    "flood_threshold flood_window_minutes ingest_max_seconds max_attempts message_max_bytes reopen_window_days "
    "reply_match_window_days sla_warning_percent spam_retention_days spam_scl_threshold ticket_retention_days warn_extensions",
    "helpdesk.IngestRecord": "mailbox received_at from_address from_name subject kind status attempts processed_at subtype classification next_attempt_at",
    "helpdesk.ResponseTemplate": "name body category is_active order",
    "helpdesk.SLATarget": "priority response_minutes resolution_minutes is_active",
    "helpdesk.Ticket": "number subject status priority impact urgency category requester_member requester_email requester_name campaign first_message_at last_activity_at resolved_at resolution_code resolution_notes unread "
    "first_responded_at closed_at response_due_at resolution_due_at response_breached resolution_breached merged_into",
    "helpdesk.TicketCategory": "name is_active order",
    "mail.LoginLinkToken": "member campaign registration expires_at used_at is_used",
    "mail.SmsConfig": "footer_enabled footer_text quiet_hours_enabled quiet_hours_start quiet_hours_end quiet_hours_timezone cost_per_segment links_enabled personal_links_enabled ticket_sms_enabled ticket_sms_template ticket_link_validity_days opt_out_sync_enabled opt_out_list_name register_redirect_path",
    "mail.SmsLinkRevocation": "reason via actor revoked_count",
    "mail.SmsLinkToken": "purpose member campaign registration expires_at first_used_at use_count revoked_at",
    "mail.SmsOptOut": "phone_number source opted_out_at last_seen_in_aws_at cleared_at contacts_unsubscribed_at note",
    "mail.TicketSms": "registration phone_number status available_at sent_at attempts",
    "projects.PastProjectsSheetConfig": "is_active name sheet_id worksheet_name auto_sync_enabled sync_interval_minutes last_synced_at sync_count",
    "system_intelligence.AssistantConversationLog": "source session_id ip_hash user message_count total_tokens last_activity_at",
    "system_intelligence.AssistantMessageLog": "conversation prompt reply results status model_id token_usage latency_ms",
    "system_intelligence.LLMProviderConfig": "name preset api_format base_url is_enabled request_timeout_seconds key_installed_at",
    "system_intelligence.SystemIntelligenceConfig": "name is_active provider model_id public_assistant_enabled public_assistant_log_enabled "
    "public_assistant_global_token_limit public_assistant_ip_token_limit public_assistant_ip_token_window_seconds "
    "public_assistant_log_retention_days public_assistant_max_context_chars public_assistant_max_estimated_input_tokens "
    "public_assistant_max_history_chars public_assistant_max_history_messages public_assistant_max_message_chars "
    "public_assistant_max_response_tokens public_assistant_starter_questions public_assistant_system_prompt "
    "public_assistant_temperature public_assistant_unavailable_message public_assistant_welcome_message",
    "token_blacklist.BlacklistedToken": "blacklisted_at",
    "token_blacklist.OutstandingToken": "user created_at expires_at",
}

EXTRA_COLUMNS = {CONNECTION_MODEL: ("owner_label", "client_host")}


def columns(model):
    names = COLUMNS[model._meta.label].split()
    for name in [*names, "created_at", "updated_at"]:
        try:
            yield model._meta.get_field(name).attname
        except FieldDoesNotExist:
            if name in names:
                raise


def projection_columns(model):
    """Describe returned fields, including display values that cannot be queried."""
    return [*columns(model), *EXTRA_COLUMNS.get(model._meta.label, ())]


# Additional search fields are explicit. These Admin lookups need not be output columns.
SEARCH_ONLY = {
    "admin.LogEntry": {"object_repr"},
    "authn.MemberImportBatch": {"file_sha256"},
    "token_blacklist.BlacklistedToken": {"token__user__id", "token__jti"},
    "helpdesk.IngestRecord": {"internet_message_id"},
    "mcp_server.McpApproval": {"reason"},
    "mcp_server.McpCallLog": {"error_message"},
    "system_intelligence.AssistantConversationLog": {"messages__prompt", "user__email"},
    CONNECTION_MODEL: {"owner__contact_emails__email_address"},
    "core.AWSCredentialConfig": {"credentials_secret_arn"},
    "core.BackgroundJob": {"dedupe_key"},
    "core.GmailAccessAccount": {"gmail_username", "imap_host"},
    "core.MicrosoftGraphAccessCheck": {"certificate_sha1"},
    "core.SMTPProviderConfig": {"host", "username"},
    "mail.LoginLinkToken": {"member__contact_emails__email_address"},
    "mail.TicketSms": {"registration__ticket_code"},
    "token_blacklist.OutstandingToken": {"user__id", "jti"},
}


def search_fields(ma, request):
    keys = set(columns(ma.model)) | SEARCH_ONLY.get(ma.model._meta.label, set())
    return [key for key in ma.get_search_fields(request) if key.lstrip("^=@") in keys]


def search(inv, keys):
    ma, request = inv.ma, inv.request
    term = inv.params.get("query")
    order = parse_ordering(ma.model, ma, request, inv.params.get("ordering"), columns=keys)
    query = ma.get_queryset(request).order_by(*order)
    if term:
        fields = search_fields(ma, request)
        if not fields:
            raise ToolError("No searchable fields in this protected view. Use the listed filters.")
        query, duplicates = safe_search_admin(ma, fields).get_search_results(request, query, term)
        if duplicates:
            query = query.distinct()
    filters = inv.params.get("filters", {})
    query = query.filter(**validate_filters(ma, request, filters, set(keys)))
    if "admin_filters" in inv.params:
        query = apply_filters(ma, request, query, inv.params["admin_filters"])
    return query


def records(inv):
    keys = list(columns(inv.ma.model))
    offset = inv.params.get("offset", 0)
    query = search(inv, keys)
    connection_records = inv.ma.model._meta.label == CONNECTION_MODEL
    if connection_records:
        query = query.select_related("owner")
    if inv.obj:
        query = query.filter(pk=inv.obj.pk)
    rows = list(query[offset : offset + 51])
    results = []
    for row in rows[:50]:
        require_permission(inv.ma, inv.request, "view", row)
        data = {"pk": str(row.pk), **{key: getattr(row, key) for key in keys}}
        if connection_records:
            data.update(owner_and_client(row))
        results.append(data)
    from ..site.configuration import SCOPES, scope_rows

    if results and inv.obj:
        results[0]["admin_url"] = admin_url(inv.obj)
    if results and inv.obj and inv.ma.model._meta.label in SCOPES:
        scopes = [data for _, data in scope_rows(inv.ma, inv.request, inv.obj)]
        results[0]["inlines"] = scopes
        inv.ctx.count_rows(len(scopes))
    inv.ctx.count_rows(len(results))
    return Plan(
        {
            "columns": projection_columns(inv.ma.model),
            "records": results,
            "next_offset": offset + 50 if len(rows) > 50 else None,
        }
    )


for label in COLUMNS:
    register_operation(
        f"{label}.records",
        f"View {label} metadata with permitted search, filters and ordering.",
        label,
        permission="view",
        read=True,
        fields={
            "pk": PK,
            "offset": {"type": "integer", "minimum": 0, "maximum": 100000},
            "query": {"type": "string", "maxLength": 256},
            "ordering": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
            "filters": {"type": "object"},
            "admin_filters": ADMIN_FILTERS,
        },
        optional=("pk", "offset", "filters", "admin_filters", "query", "ordering"),
    )(records)
