(function () {
    'use strict';
    /**
     * Labelled form controls for the question editor (window.ITGDynamicFormBuilder.fields).
     *
     * Every control carries data-df-item (the item id), data-df-field (what it edits, read by builder-panels/events.js)
     * and data-df-focus-key (so focus and caret survive a re-render). Controls never get a `name`: the builder posts
     * only the hidden schema textarea, never its own inputs.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var DETACHED_FORM = 'df-builder-detached-controls';

    function controlId(itemId, key) {
        return 'df-' + itemId + '-' + String(key).replace(/[^A-Za-z0-9_-]/g, '-');
    }

    /**
     * Base attributes of a control: `extra` adds data-df-key, data-df-kind, data-df-option, ...
     * `form` names a form that does not exist, so the control has no form owner: it is never posted, never blocks the
     * admin form's submit through browser constraint validation (min/max/step), and Enter cannot submit the page.
     */
    function attrs(itemId, field, key, extra) {
        var result = {
            id: controlId(itemId, key),
            form: DETACHED_FORM,
            'data-df-item': itemId,
            'data-df-field': field,
            'data-df-focus-key': itemId + '|' + key,
        };
        Object.keys(extra || {}).forEach(function (name) { result[name] = extra[name]; });
        return result;
    }

    function hintNode(id, hint) {
        return hint ? NS.util.el('p', {className: 'df-field__hint', id: id + '-hint', text: hint}) : null;
    }

    function wrap(control, label, hint, className) {
        var el = NS.util.el;
        if (hint) control.setAttribute('aria-describedby', control.id + '-hint');
        return el('div', {className: 'df-field' + (className ? ' ' + className : '')}, [
            el('label', {className: 'df-field__label', for: control.id, text: label}),
            control,
            hintNode(control.id, hint),
        ]);
    }

    /** opts: key (defaults to field), hint, maxlength, placeholder, required, inputType, extra (more attributes). */
    function text(itemId, field, label, value, opts) {
        var o = opts || {};
        var key = o.key || field;
        var props = attrs(itemId, field, key, o.extra);
        props.type = o.inputType || 'text';
        props.className = 'df-input';
        props.maxlength = o.maxlength;
        props.placeholder = o.placeholder;
        props['aria-required'] = o.required ? 'true' : null;
        props.value = value === undefined || value === null ? '' : value;
        return wrap(NS.util.el('input', props), label, o.hint, o.className);
    }

    function textarea(itemId, field, label, value, opts) {
        var o = opts || {};
        var props = attrs(itemId, field, o.key || field, o.extra);
        props.className = 'df-input df-input--area';
        props.rows = o.rows || 3;
        props.maxlength = o.maxlength;
        props['aria-required'] = o.required ? 'true' : null;
        props.value = value === undefined || value === null ? '' : value;
        return wrap(NS.util.el('textarea', props), label, o.hint, o.className);
    }

    /** opts: step, min, max, hint, extra. */
    function number(itemId, field, label, value, opts) {
        var o = opts || {};
        var props = attrs(itemId, field, o.key || field, o.extra);
        props.type = 'number';
        props.className = 'df-input df-input--number';
        props.step = o.step || 'any';
        props.min = typeof o.min === 'number' ? o.min : null;
        props.max = typeof o.max === 'number' ? o.max : null;
        props.inputmode = o.step === 1 ? 'numeric' : 'decimal';
        props.value = typeof value === 'number' ? value : '';
        return wrap(NS.util.el('input', props), label, o.hint, o.className);
    }

    /** `choices` is a list of [value, label]; a null value is shown as the empty choice. */
    function select(itemId, field, label, value, choices, opts) {
        var o = opts || {};
        var el = NS.util.el;
        var props = attrs(itemId, field, o.key || field, o.extra);
        props.className = 'df-input df-select';
        var options = choices.map(function (choice) {
            var optionValue = choice[0] === null || choice[0] === undefined ? '' : String(choice[0]);
            return el('option', {value: optionValue, text: choice[1]});
        });
        props.value = value === null || value === undefined ? '' : String(value);
        return wrap(el('select', props, options), label, o.hint, o.className);
    }

    /** A checkbox with its label to the right. opts: key, hint, extra, className. */
    function checkbox(itemId, field, label, checked, opts) {
        var o = opts || {};
        var el = NS.util.el;
        var props = attrs(itemId, field, o.key || field, o.extra);
        props.type = 'checkbox';
        props.className = 'df-check__input';
        props.checked = Boolean(checked);
        var input = el('input', props);
        if (o.hint) input.setAttribute('aria-describedby', input.id + '-hint');
        return el('div', {className: 'df-check' + (o.className ? ' ' + o.className : '')}, [
            input,
            el('label', {className: 'df-check__label', for: input.id, text: label}),
            hintNode(input.id, o.hint),
        ]);
    }

    /** A group of checkboxes (file types, default answers) inside a fieldset with a legend. */
    function checkboxGroup(itemId, field, legend, choices, selected, opts) {
        var o = opts || {};
        var el = NS.util.el;
        var picked = Array.isArray(selected) ? selected : [];
        var boxes = choices.map(function (choice) {
            var extra = {'data-df-value': String(choice[0])};
            Object.keys(o.extra || {}).forEach(function (name) { extra[name] = o.extra[name]; });
            return checkbox(itemId, field, choice[1], picked.indexOf(choice[0]) >= 0, {
                key: (o.key || field) + '-' + choice[0], extra: extra, className: 'df-check--inline',
            });
        });
        return el('fieldset', {className: 'df-field df-fieldset'}, [
            el('legend', {className: 'df-field__label', text: legend}),
            el('div', {className: 'df-check-row'}, boxes),
            o.hint ? el('p', {className: 'df-field__hint', text: o.hint}) : null,
        ]);
    }

    /** A read-only line of text in the editor (used for notes such as "filled from the member profile"). */
    function note(textValue, className) {
        return NS.util.el('p', {className: 'df-note' + (className ? ' ' + className : ''), text: textValue});
    }

    NS.fields = {
        controlId: controlId,
        text: text,
        textarea: textarea,
        number: number,
        select: select,
        checkbox: checkbox,
        checkboxGroup: checkboxGroup,
        note: note,
        DETACHED_FORM: DETACHED_FORM,
    };
})();
