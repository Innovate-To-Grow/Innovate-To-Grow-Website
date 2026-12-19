(function () {
    'use strict';
    /**
     * Type settings rendered from each field type's config spec (window.ITGDynamicFormBuilder.configInputs).
     *
     * A spec entry is {key, label, kind, choices?, min?, max?, default?, help?} with kind one of int, number, text,
     * textarea, bool, select, options, domains, filetypes, date, time, datetime. Controls carry data-df-field="config",
     * data-df-key and data-df-kind; builder-panels/events.js turns their values back into config values.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var FILE_TYPES = [['pdf', 'PDF'], ['docx', 'Word (.docx)'], ['xlsx', 'Excel (.xlsx)'], ['pptx', 'PowerPoint (.pptx)'],
        ['png', 'PNG image'], ['jpeg', 'JPEG image'], ['txt', 'Plain text (.txt)'], ['csv', 'CSV']];
    var INPUT_TYPES = {date: 'date', time: 'time', datetime: 'datetime-local'};

    /** Normalise spec choices given as [[value, label]], [{value, label}] or [value]. */
    function choicesOf(field) {
        return (field.choices || []).map(function (choice) {
            if (Array.isArray(choice)) return [choice[0], String(choice.length > 1 ? choice[1] : choice[0])];
            if (NS.util.isPlainObject(choice)) return [choice.value, String(choice.label !== undefined ? choice.label : choice.value)];
            return [choice, String(choice)];
        });
    }

    function hasEmptyChoice(choices) {
        return choices.some(function (choice) { return choice[0] === null || choice[0] === undefined || choice[0] === ''; });
    }

    function renderField(item, field) {
        var F = NS.fields;
        var key = field.key;
        var label = field.label || key;
        var value = item.config[key];
        var opts = {key: 'config-' + key, hint: field.help, extra: {'data-df-key': key, 'data-df-kind': field.kind}};
        switch (field.kind) {
            case 'int':
            case 'number':
                opts.step = field.kind === 'int' ? 1 : 'any';
                opts.min = field.min;
                opts.max = field.max;
                return F.number(item.id, 'config', label, value, opts);
            case 'bool':
                return F.checkbox(item.id, 'config', label, value === undefined ? Boolean(field.default) : value, opts);
            case 'select': {
                var choices = choicesOf(field);
                if (!hasEmptyChoice(choices) && (field.default === null || field.default === undefined)) {
                    choices.unshift([null, 'None']);
                }
                if (choices.some(function (choice) { return typeof choice[0] === 'number'; })) {
                    opts.extra['data-df-choice-type'] = 'number';
                }
                return F.select(item.id, 'config', label, value === undefined ? field.default : value, choices, opts);
            }
            case 'textarea':
                opts.maxlength = typeof field.max_length === 'number' ? field.max_length : null;
                return F.textarea(item.id, 'config', label, value, opts);
            case 'domains':
                opts.hint = field.help || 'One domain per line (or separated by commas), for example ucmerced.edu.';
                return F.textarea(item.id, 'config', label, Array.isArray(value) ? value.join('\n') : '', opts);
            case 'filetypes': {
                var types = field.choices && field.choices.length ? choicesOf(field) : FILE_TYPES;
                return F.checkboxGroup(item.id, 'config', label, types, Array.isArray(value) ? value : field.default, opts);
            }
            case 'date':
            case 'time':
            case 'datetime':
                opts.inputType = INPUT_TYPES[field.kind];
                return F.text(item.id, 'config', label, value, opts);
            default:
                opts.maxlength = typeof field.max_length === 'number' ? field.max_length : null;
                return F.text(item.id, 'config', label, value, opts);
        }
    }

    /** The "Answer settings" fieldset of a question, or null when its type has no settings. */
    function render(item, spec) {
        var el = NS.util.el;
        var fields = spec && Array.isArray(spec.config) ? spec.config : [];
        if (!fields.length) return null;
        var options = fields.filter(function (field) { return field.kind === 'options'; });
        var others = fields.filter(function (field) { return field.kind !== 'options'; });
        return el('fieldset', {className: 'df-section'}, [
            el('legend', {className: 'df-section__title', text: 'Answer settings'}),
        ].concat(options.map(function (field) { return NS.options.render(item, field); }), [
            others.length ? el('div', {className: 'df-grid'}, others.map(function (field) { return renderField(item, field); })) : null,
        ]));
    }

    /** The config value a control holds, or undefined to drop the key (empty numbers, dates and choices). */
    function readValue(control, card) {
        var kind = control.getAttribute('data-df-kind');
        var key = control.getAttribute('data-df-key');
        var raw = control.value;
        if (kind === 'bool') return control.checked;
        if (kind === 'filetypes') {
            var boxes = card ? card.querySelectorAll('input[data-df-field="config"][data-df-key="' + key + '"]') : [];
            return Array.prototype.filter.call(boxes, function (box) { return box.checked; }).map(function (box) {
                return box.getAttribute('data-df-value');
            });
        }
        if (kind === 'domains') {
            return raw.split(/[\s,;]+/).map(function (part) {
                return part.trim().toLowerCase().replace(/^@+/, '').replace(/\.+$/, '');
            }).filter(Boolean);
        }
        if (kind === 'int' || kind === 'number') {
            if (raw === '') return undefined;
            var parsed = Number(raw);
            return Number.isFinite(parsed) ? parsed : undefined;
        }
        if (kind === 'select') {
            if (raw === '') return null;
            return control.getAttribute('data-df-choice-type') === 'number' ? Number(raw) : raw;
        }
        if (kind === 'date' || kind === 'time' || kind === 'datetime') return raw === '' ? undefined : raw;
        return raw;
    }

    /** Store a control's value in item.config; returns true when the value changed. */
    function apply(item, control, card) {
        var key = control.getAttribute('data-df-key');
        if (!key || key === '__proto__' || key === 'constructor' || key === 'prototype') return false;
        var before = JSON.stringify(item.config[key]);
        var value = readValue(control, card);
        if (value === undefined) delete item.config[key];
        else item.config[key] = value;
        return JSON.stringify(item.config[key]) !== before;
    }

    NS.configInputs = {render: render, renderField: renderField, apply: apply, choicesOf: choicesOf, FILE_TYPES: FILE_TYPES};
})();
