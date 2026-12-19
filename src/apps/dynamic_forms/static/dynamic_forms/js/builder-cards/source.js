(function () {
    'use strict';
    /**
     * Source (User input / Member profile) and verification settings (window.ITGDynamicFormBuilder.source).
     *
     * The Member profile source is offered only for types whose metadata names a profile_field; the profile field is
     * always the type's own mapping, never something an admin types. Verification is offered only for types with
     * supports_verification (email, phone) and is independent from "Required".
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var SOURCE_CHOICES = [['user_input', 'User input'], ['member_profile', 'Member profile']];
    var VERIFY_CHOICES = [['none', 'Not required'], ['required', 'Required']];

    function isLinkedAccess(mode) {
        return mode === 'login_required' || mode === 'restricted';
    }

    function sourceControls(item, spec, accessMode) {
        var F = NS.fields;
        var linked = item.source === 'member_profile';
        var hint = linked
            ? 'Filled from the signed-in member\u2019s account. Placeholder and default answer are not used.'
            : 'Respondents type the answer themselves.';
        if (!isLinkedAccess(accessMode)) hint += ' Member profile needs Login Required or Restricted access.';
        var controls = [F.select(item.id, 'source', 'Source', item.source || 'user_input', SOURCE_CHOICES, {hint: hint})];
        if (linked) {
            controls.push(F.checkbox(item.id, 'allow_inline_edit', 'Allow inline edit',
                !item.account || item.account.allow_inline_edit !== false, {
                    hint: spec.supports_verification
                        ? 'Allow adding a contact or removing a new, unverified one. Members can always choose and verify saved contacts.'
                        : 'Members can update their account here after confirming their identity with a code.',
                }));
        }
        return controls;
    }

    function verificationControls(item) {
        var F = NS.fields;
        var verification = item.verification || {};
        var required = verification.mode === 'required';
        var controls = [F.select(item.id, 'verification_mode', 'Verification', required ? 'required' : 'none', VERIFY_CHOICES, {
            hint: 'Respondents confirm the contact with a one-time code. An optional question can still be left blank.',
        })];
        if (required) {
            controls.push(F.checkbox(item.id, 'accept_account_verified', 'Accept previously verified contacts',
                verification.accept_account_verified !== false, {
                    hint: 'Allow a verified account contact without a new code. Turn off to require a separate code for this form.',
                }));
        }
        return controls;
    }

    /** The "Source and verification" fieldset, or null when the type supports neither. */
    function render(item, spec, accessMode) {
        if (!spec) return null;
        var controls = [];
        if (spec.supports_source && spec.profile_field) controls = controls.concat(sourceControls(item, spec, accessMode));
        if (spec.supports_verification) controls = controls.concat(verificationControls(item));
        if (!controls.length) return null;
        var el = NS.util.el;
        return el('fieldset', {className: 'df-section'}, [
            el('legend', {className: 'df-section__title', text: 'Source and verification'}),
            el('div', {className: 'df-grid'}, controls),
        ]);
    }

    /** Apply a source/verification control; returns true when the item changed. */
    function apply(item, spec, control) {
        var field = control.getAttribute('data-df-field');
        var before = JSON.stringify([item.source, item.account, item.verification]);
        if (!item.account) item.account = {profile_field: null, allow_inline_edit: true};
        if (!item.verification) item.verification = {mode: 'none', accept_account_verified: true};
        if (field === 'source') {
            var linked = control.value === 'member_profile' && Boolean(spec && spec.supports_source && spec.profile_field);
            item.source = linked ? 'member_profile' : 'user_input';
            item.account.profile_field = linked ? spec.profile_field : null;
        } else if (field === 'allow_inline_edit') {
            item.account.allow_inline_edit = control.checked;
        } else if (field === 'verification_mode') {
            item.verification.mode = control.value === 'required' ? 'required' : 'none';
        } else if (field === 'accept_account_verified') {
            item.verification.accept_account_verified = control.checked;
        }
        return JSON.stringify([item.source, item.account, item.verification]) !== before;
    }

    NS.source = {render: render, apply: apply, isLinkedAccess: isLinkedAccess};
})();
