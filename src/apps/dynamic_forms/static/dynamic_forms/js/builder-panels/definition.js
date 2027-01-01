(function () {
    'use strict';
    /**
     * The preview definition (window.ITGDynamicFormBuilder.definition): the builder's current draft in the shape of
     * the public form definition (GET dynamic-forms/<slug>/), always with status "open", so the frontend renders the
     * unsaved draft exactly like a live form. Title, description, access mode and settings are read live from the
     * Django inputs of the admin form when they exist (#id_title, #id_description, access_mode, #id_draft_settings).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    // The slugs the SPA's dynamic_form block accepts (DynamicFormBlock.tsx); anything else renders "Choose a form".
    var SLUG = /^[a-z0-9][a-z0-9_-]{0,79}$/;
    var FALLBACK_SLUG = 'preview';

    function liveValue(id, fallback) {
        var node = document.getElementById(id);
        return node && typeof node.value === 'string' ? node.value : fallback;
    }

    function numberOr(value, fallback) {
        return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
    }

    /** Draft settings (section 3.4 shape) or already-flat public settings, from the settings textarea or the config. */
    function draftSettings(app) {
        var preview = app.config.preview || {};
        var node = document.getElementById(app.config.settingsTextareaId || 'id_draft_settings');
        if (node && typeof node.value === 'string' && node.value.trim()) {
            try {
                var parsed = JSON.parse(node.value);
                if (NS.util.isPlainObject(parsed)) return parsed;
            } catch (e) {
                // An unreadable settings field falls back to the settings the page was rendered with.
            }
        }
        return NS.util.isPlainObject(preview.settings) ? preview.settings : {};
    }

    function publicSettings(settings) {
        var confirmation = NS.util.isPlainObject(settings.confirmation) ? settings.confirmation : {};
        var limit = NS.util.isPlainObject(settings.submission_limit) ? settings.submission_limit : {};
        return {
            confirmation_type: settings.confirmation_type || confirmation.type || 'message',
            confirmation_message: settings.confirmation_message || confirmation.message || '',
            allow_save_resume: Boolean(settings.allow_save_resume),
            allow_response_editing: Boolean(settings.allow_response_editing),
            edit_window_hours: numberOr(settings.edit_window_hours, 72),
            max_total_upload_mb: numberOr(settings.max_total_upload_mb, 50),
            submission_limit_mode: settings.submission_limit_mode || limit.mode || 'multiple',
            submission_limit_field_id: settings.submission_limit_field_id !== undefined
                ? settings.submission_limit_field_id : limit.field_id || null,
        };
    }

    function liveNumber(id, fallback) {
        var value = Number(liveValue(id, ''));
        return Number.isInteger(value) && value > 0 ? value : fallback;
    }

    function liveChecked(id, fallback) {
        var node = document.getElementById(id);
        return node && node.type === 'checkbox' ? node.checked : fallback;
    }

    function liveSettings(app) {
        var saved = publicSettings(draftSettings(app));
        return {
            confirmation_type: liveValue('id_confirmation_type', saved.confirmation_type),
            confirmation_message: liveValue('id_confirmation_message', saved.confirmation_message),
            allow_save_resume: liveChecked('id_allow_save_resume', saved.allow_save_resume),
            allow_response_editing: liveChecked('id_allow_response_editing', saved.allow_response_editing),
            edit_window_hours: liveNumber('id_edit_window_hours', saved.edit_window_hours),
            max_total_upload_mb: liveNumber('id_max_total_upload_mb', saved.max_total_upload_mb),
            submission_limit_mode: liveValue('id_limit_mode', saved.submission_limit_mode),
            submission_limit_field_id: liveValue('id_limit_field_id', saved.submission_limit_field_id) || null,
        };
    }

    function liveDomains(preview) {
        var raw = liveValue('id_allowed_email_domains', null);
        if (raw === null) return Array.isArray(preview.allowedEmailDomains) ? preview.allowedEmailDomains.slice() : [];
        var domains = raw.toLowerCase().split(/[,\s]+/).map(function (entry) { return entry.replace(/^@+/, ''); });
        return domains.filter(function (domain, i) { return domain && domains.indexOf(domain) === i; });
    }

    /** The live slug input (else the configured slug), lower-cased; a placeholder while it is blank or invalid. */
    function slugOf(preview) {
        var slug = String(liveValue('id_slug', '') || preview.formSlug || '').trim().toLowerCase();
        return SLUG.test(slug) ? slug : FALLBACK_SLUG;
    }

    function build(app) {
        var preview = app.config.preview || {};
        var mode = app.accessMode();
        var slug = slugOf(preview);
        return {
            id: preview.formId || 'preview',
            slug: slug,
            title: liveValue('id_title', preview.title || ''),
            description: liveValue('id_description', preview.description || ''),
            status: 'open',
            status_reason: '',
            opens_at: null,
            closes_at: null,
            closed_message: liveValue('id_closed_message', preview.closedMessage || ''),
            access: {
                mode: mode,
                requires_login: mode === 'login_required' || mode === 'restricted',
                allowed_email_domains: liveDomains(preview),
            },
            version: {id: preview.versionId || 'preview', number: numberOr(preview.versionNumber, 0)},
            items: NS.util.clone(app.store.items()),
            settings: liveSettings(app),
            standalone_url: null,
        };
    }

    /** The cms-block-preview block that renders the definition (presentation options as a CMS block would set them). */
    function block(app) {
        var definition = build(app);
        return {
            block_type: 'dynamic_form',
            sort_order: 0,
            data: {
                form_slug: definition.slug,
                show_title: true,
                show_description: true,
                width: 'standard',
                show_progress: true,
                preview_definition: definition,
            },
        };
    }

    NS.definition = {build: build, block: block, publicSettings: publicSettings};
})();
