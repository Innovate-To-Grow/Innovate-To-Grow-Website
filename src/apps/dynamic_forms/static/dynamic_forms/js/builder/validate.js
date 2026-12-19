(function () {
    'use strict';
    /**
     * Client-side checks that mirror the server's schema rules (services/schema/validation), with the same
     * messages where possible, so admins see problems while they edit. The server stays authoritative: its errors
     * are shown next to these (window.ITGDynamicFormBuilder.validate).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var LIMIT_NAMES = {label: 'Question', help_text: 'Help text', placeholder: 'Placeholder', error_message: 'Error message', text: 'Text'};
    var MAX_ITEMS = 200;
    var MAX_OPTION_LABEL = 200;
    var DOMAIN = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;
    var LINK_ERROR = 'Account-linked fields need Login Required or Restricted access.';
    var TEMPORAL = 'The earliest allowed value cannot be after the latest allowed value.';
    var ORDERED = [
        ['min_length', 'max_length', 'Minimum length cannot be greater than maximum length.'],
        ['min', 'max', 'Minimum cannot be greater than maximum.'],
        ['min_selections', 'max_selections', 'Minimum selections cannot be greater than maximum selections.'],
        ['min_date', 'max_date', TEMPORAL], ['min_time', 'max_time', TEMPORAL], ['min_datetime', 'max_datetime', TEMPORAL],
    ];
    var REQUIRES = [
        ['require_middle', 'show_middle', 'A required middle name must also be shown.'],
        ['link_label', 'link_url', 'Add a link URL or remove the link text.'],
    ];
    var CHOICE_TYPES = {single_choice: true, dropdown: true};

    function isEmpty(value) {
        return value === undefined || value === null || (typeof value === 'string' && !value.trim()) || (Array.isArray(value) && !value.length);
    }

    /** config[key], or the spec default when it is missing (as the server resolves it). */
    function resolved(item, spec, key) {
        var value = item.config[key];
        if (value !== undefined && value !== null) return value;
        var field = (spec.config || []).filter(function (entry) { return entry.key === key; })[0];
        return field ? field.default : undefined;
    }

    function checkOptions(field, options, say) {
        if (typeof field.max_items === 'number' && options.length > field.max_items) say('Use at most ' + field.max_items + ' options.');
        var seen = {};
        var duplicates = [];
        var blank = false;
        var tooLong = false;
        var markup = '';
        options.forEach(function (option) {
            var label = NS.util.trim(option && option.label);
            var key = label.toLowerCase();
            markup = markup || NS.textRules.plainTextError(label);
            if (!label) blank = true;
            else if (label.length > MAX_OPTION_LABEL) tooLong = true;
            else if (seen[key] && duplicates.indexOf(key) < 0) {
                duplicates.push(key);
                say('The option "' + label + '" is listed more than once.');
            }
            seen[key] = true;
        });
        if (markup) say(markup);
        if (blank) say('Every option needs a label.');
        if (tooLong) say('Option label must be at most ' + MAX_OPTION_LABEL + ' characters.');
    }

    function checkNumber(field, value, errors) {
        var whole = field.kind === 'int';
        var bad = typeof value !== 'number' || !Number.isFinite(value) || (whole && Math.floor(value) !== value)
            || (typeof field.min === 'number' && value < field.min) || (typeof field.max === 'number' && value > field.max);
        if (!bad) return;
        var range = typeof field.min === 'number' && typeof field.max === 'number' ? ' between ' + field.min + ' and ' + field.max : '';
        errors.push(field.label + ' must be ' + (whole ? 'a whole number' : 'a number') + range + '.');
    }

    function checkField(item, field, errors) {
        var value = item.config[field.key];
        var required = field.required || field.kind === 'options';
        var before = errors.length;
        // Like the server, a message that does not name the setting is prefixed with its label.
        var say = function (message) { errors.push(message.indexOf(field.label) === 0 ? message : field.label + ': ' + message); };
        if (field.kind === 'filetypes' && Array.isArray(value) && !value.length) say('Allow at least one file type.');
        else if (isEmpty(value)) {
            if (required) say(field.kind === 'options' ? 'Add at least one option.' : field.label + ' is required.');
        } else if (field.kind === 'options') checkOptions(field, value, say);
        else if (field.kind === 'int' || field.kind === 'number') checkNumber(field, value, errors);
        else if (field.kind === 'text' && field.format === 'link') {
            var linkProblem = NS.textRules.linkError(value, field.label, field.max_length);
            if (linkProblem) say(linkProblem);
        } else if (field.kind === 'text' || field.kind === 'textarea') {
            var textProblem = NS.textRules.plainTextError(String(value));
            if (textProblem) say(textProblem);
            else if (typeof field.max_length === 'number' && value.length > field.max_length) say(field.label + ' must be at most ' + field.max_length + ' characters.');
        } else if (field.kind === 'domains') {
            var bad = value.filter(function (domain) { return !DOMAIN.test(String(domain)); })[0];
            if (bad) say('"' + bad + '" is not a valid email domain (for example ucmerced.edu).');
            else if (typeof field.max_items === 'number' && value.length > field.max_items) say('Use at most ' + field.max_items + ' email domains.');
        }
        return errors.length > before;
    }

    function checkCrossFields(item, spec, errors) {
        var get = function (key) { return resolved(item, spec, key); };
        var keys = (spec.config || []).map(function (field) { return field.key; });
        ORDERED.forEach(function (rule) {
            var low = get(rule[0]);
            var high = get(rule[1]);
            if (keys.indexOf(rule[0]) < 0 || isEmpty(low) || isEmpty(high) || typeof low !== typeof high) return;
            if (low > high) errors.push(rule[2]);
        });
        REQUIRES.forEach(function (rule) {
            if (keys.indexOf(rule[0]) >= 0 && get(rule[0]) && !get(rule[1])) errors.push(rule[2]);
        });
        if (get('integer_only') && [get('min'), get('max')].some(function (v) { return typeof v === 'number' && Math.floor(v) !== v; })) {
            errors.push('Minimum and maximum must be whole numbers when only whole numbers are accepted.');
        }
        var count = Array.isArray(item.config.options) ? item.config.options.length : 0;
        if (keys.indexOf('max_selections') >= 0 && [get('min_selections'), get('max_selections')].some(function (v) { return typeof v === 'number' && v > count; })) {
            errors.push('Selection limits cannot be greater than the number of options.');
        }
    }

    function checkDefault(item, spec, errors) {
        var value = item.default;
        if (isEmpty(value) || item.source === 'member_profile' || !spec.supports_default) return;
        var ids = (Array.isArray(item.config.options) ? item.config.options : []).map(function (option) { return option.id; });
        var outside = CHOICE_TYPES[item.type] ? ids.indexOf(value) < 0
            : item.type === 'checkboxes' ? !Array.isArray(value) || value.some(function (id) { return ids.indexOf(id) < 0; }) : false;
        if (outside) errors.push('Default answer: choose one of the options.');
        var low = item.type === 'rating' ? 1 : resolved(item, spec, 'min');
        var high = resolved(item, spec, 'max');
        if (typeof value === 'number' && ((typeof low === 'number' && value < low) || (typeof high === 'number' && value > high))) {
            errors.push('Default answer: the value is outside the allowed range.');
        }
    }

    function checkQuestion(item, spec, linkedAccess, errors) {
        if (!NS.util.trim(item.label)) errors.push('Add the question text.');
        NS.textRules.checkTexts(item, ['label', 'help_text', 'placeholder', 'error_message'], LIMIT_NAMES, errors);
        if (item.source === 'member_profile') {
            if (!spec.supports_source || !spec.profile_field) errors.push(spec.label + ' questions cannot be filled from the account.');
            else if (!linkedAccess) errors.push(LINK_ERROR);
        }
        // Like the server: cross-field checks only on valid settings, the default answer only on a valid config.
        var configErrors = (spec.config || []).filter(function (field) { return checkField(item, field, errors); }).length;
        if (configErrors) return;
        var before = errors.length;
        checkCrossFields(item, spec, errors);
        if (errors.length === before) checkDefault(item, spec, errors);
    }

    function checkLayout(item, spec, errors) {
        var required = spec.required_layout_fields || [];
        NS.textRules.checkTexts(item, ['label', 'text'], {label: 'Title', text: 'Text'}, errors);
        if (required.indexOf('label') >= 0 && !NS.util.trim(item.label)) errors.push('Add a title.');
        if (required.indexOf('text') >= 0 && !NS.util.trim(item.text)) errors.push('Add some text.');
    }

    /** Errors keyed by item id plus form-level errors, for the items of `store` and the current access mode. */
    function run(store, accessMode) {
        var linkedAccess = accessMode === 'login_required' || accessMode === 'restricted';
        var byId = {};
        var global = [];
        var seen = {};
        var count = 0;
        var items = store.items();
        if (items.length > MAX_ITEMS) global.push('A form can have at most ' + MAX_ITEMS + ' items.');
        items.forEach(function (item) {
            var errors = [];
            var spec = store.specOf(item);
            if (seen[item.id]) errors.push('This id is used by more than one item.');
            seen[item.id] = true;
            if (!spec) errors.push('Unknown question type.');
            else if (spec.category === 'layout') checkLayout(item, spec, errors);
            else checkQuestion(item, spec, linkedAccess, errors);
            if (errors.length) byId[item.id] = errors;
            count += errors.length;
        });
        return {byId: byId, global: global, count: count + global.length};
    }

    // ORDERED / REQUIRES are exposed for the registry drift test (builder_metadata()'s per-type "checks").
    NS.validate = {run: run, LINK_ERROR: LINK_ERROR, isEmpty: isEmpty, ORDERED: ORDERED, REQUIRES: REQUIRES};
})();
