(function () {
    'use strict';
    /**
     * The editing body of one card (window.ITGDynamicFormBuilder.editor): wording, requiredness, answer type,
     * source and verification, type settings and default answer for questions; title and text for layout items.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    // Used only when the metadata has no layout_fields (older payloads); the registry is authoritative.
    var LAYOUT_FIELDS = {section: ['label', 'text'], heading: ['label', 'text'], description: ['text']};
    var LAYOUT_NOTES = {
        page_break: 'Items after this break appear on the next page of the form.',
        section: 'Items below belong to this section until the next section or page break.',
    };

    function typeChoices(store, item) {
        return store.fieldTypes().filter(function (spec) {
            return spec.category !== 'layout' && store.allowsType(item.id, spec.type);
        }).map(function (spec) {
            return [spec.type, spec.label || spec.type];
        });
    }

    var TYPE_HINT = 'Changing the type resets its settings and default answer.';
    var PUBLISHED_TYPE_HINT = TYPE_HINT + ' This question is in a published version, so only compatible types are listed; '
        + 'add a new question to collect a different kind of answer.';

    function renderLayout(item, spec) {
        var F = NS.fields;
        var fields = Array.isArray(spec.layout_fields) ? spec.layout_fields : LAYOUT_FIELDS[item.type] || [];
        var required = Array.isArray(spec.required_layout_fields) ? spec.required_layout_fields : [];
        var parts = [];
        if (fields.indexOf('label') >= 0) {
            var needed = required.indexOf('label') >= 0;
            parts.push(F.text(item.id, 'label', needed ? 'Title' : 'Title (optional)', item.label, {maxlength: 300, required: needed}));
        }
        if (fields.indexOf('text') >= 0) {
            var textNeeded = required.indexOf('text') >= 0;
            parts.push(F.textarea(item.id, 'text', textNeeded ? 'Text' : 'Description (optional)', item.text, {
                maxlength: 2000, rows: textNeeded ? 4 : 3, required: textNeeded,
            }));
        }
        if (LAYOUT_NOTES[item.type]) parts.push(F.note(LAYOUT_NOTES[item.type]));
        else if (!fields.length) parts.push(F.note((spec.description ? spec.description + ' ' : '') + 'It has nothing to configure.'));
        return NS.util.el('div', {className: 'df-editor df-editor--layout'}, parts);
    }

    function renderQuestion(app, item, spec) {
        var F = NS.fields;
        var el = NS.util.el;
        var linked = item.source === 'member_profile';
        var top = el('div', {className: 'df-grid df-grid--top'}, [
            F.select(item.id, 'type', 'Answer type', item.type, typeChoices(app.store, item), {
                hint: app.store.isPublished(item.id) ? PUBLISHED_TYPE_HINT : TYPE_HINT,
            }),
            F.checkbox(item.id, 'required', 'Required', item.required === true, {
                className: 'df-check--top',
                hint: linked ? 'Members must have (or add) this value.' : 'Respondents must answer this question.',
            }),
        ]);
        var parts = [
            top,
            F.text(item.id, 'label', 'Question', item.label, {maxlength: 300, required: true}),
            F.textarea(item.id, 'help_text', 'Help text (optional)', item.help_text, {maxlength: 2000, rows: 2}),
        ];
        if (spec.supports_placeholder && !linked) {
            parts.push(F.text(item.id, 'placeholder', 'Placeholder (optional)', item.placeholder, {maxlength: 200}));
        }
        parts.push(NS.source.render(item, spec, app.accessMode()));
        parts.push(NS.configInputs.render(item, spec));
        parts.push(NS.defaults.render(item, spec));
        parts.push(F.text(item.id, 'error_message', 'Custom error message (optional)', item.error_message, {
            maxlength: 300,
            hint: 'Shown instead of the standard message when the answer is missing or invalid.',
        }));
        return el('div', {className: 'df-editor'}, parts);
    }

    function renderUnknown(item) {
        return NS.util.el('div', {className: 'df-editor'}, [
            NS.fields.note('This item has the type "' + item.type + '", which this builder does not know. '
                + 'It is kept as saved; remove it if it is no longer needed.', 'df-note--warning'),
        ]);
    }

    function render(app, item) {
        var spec = app.store.specOf(item);
        if (!spec) return renderUnknown(item);
        if (spec.category === 'layout') return renderLayout(item, spec);
        return renderQuestion(app, item, spec);
    }

    /** Apply a text field or checkbox the editor owns (label, help_text, placeholder, error_message, text, required). */
    function applyBasic(item, control) {
        var field = control.getAttribute('data-df-field');
        var before = JSON.stringify(item[field]);
        if (field === 'required') item.required = control.checked;
        else item[field] = control.value;
        return JSON.stringify(item[field]) !== before;
    }

    NS.editor = {render: render, applyBasic: applyBasic};
})();
