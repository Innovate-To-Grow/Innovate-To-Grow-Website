(function () {
    'use strict';
    /**
     * The "Default answer" control of a question (window.ITGDynamicFormBuilder.defaults).
     *
     * Shown only for types whose metadata has supports_default and only for User input questions (the server
     * ignores defaults of member-profile questions). The control's data-df-parse says how its value is stored:
     * string, number, int, bool or option (an option id); checkbox questions use one box per option.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var NONE = [null, 'No default'];
    var HINT = 'Pre-filled answer. Respondents can change it.';

    function optionChoices(item) {
        var options = item.config && Array.isArray(item.config.options) ? item.config.options : [];
        return options.map(function (option, index) {
            return [option.id, NS.util.trim(option.label) || 'Option ' + (index + 1)];
        });
    }

    function scaleChoices(low, high) {
        var choices = [NONE];
        for (var value = low; value <= high && choices.length <= 12; value += 1) choices.push([value, String(value)]);
        return choices;
    }

    function numberOr(value, fallback) {
        return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
    }

    // Fallback when the metadata has no default_kind; the registry's default_kind is authoritative.
    var KIND_BY_TYPE = {single_choice: 'option', dropdown: 'option', checkboxes: 'options', yes_no: 'bool', rating: 'int',
        linear_scale: 'int', number: 'number', date: 'date', time: 'time', datetime: 'datetime', paragraph: 'textarea'};

    /** The scale's values; a saved default outside the scale stays listed (and selected) so the editor shows it. */
    function scaleFor(item) {
        var config = item.config || {};
        var choices = item.type === 'rating' ? scaleChoices(1, numberOr(config.max, 5))
            : scaleChoices(numberOr(config.min, 1), numberOr(config.max, 5));
        var value = item.default;
        var listed = choices.some(function (choice) { return choice[0] === value; });
        if (typeof value === 'number' && !listed) choices.push([value, value + ' (outside the scale)']);
        return choices;
    }

    function isScale(item) {
        return item.type === 'rating' || item.type === 'linear_scale';
    }

    function render(item, spec) {
        if (!spec || !spec.supports_default || item.source === 'member_profile') return null;
        var F = NS.fields;
        var value = item.default;
        var label = 'Default answer';
        var opts = function (parse) { return {key: 'default', hint: HINT, extra: {'data-df-parse': parse}}; };
        var kind = spec.default_kind || KIND_BY_TYPE[item.type] || 'text';
        if (kind === 'option') return F.select(item.id, 'default', label, value, [NONE].concat(optionChoices(item)), opts('option'));
        if (kind === 'options') {
            return F.checkboxGroup(item.id, 'default-multi', 'Default answers', optionChoices(item), value, {key: 'default', hint: HINT});
        }
        if (kind === 'bool') {
            return F.select(item.id, 'default', label, typeof value === 'boolean' ? String(value) : null,
                [NONE, ['true', 'Yes'], ['false', 'No']], opts('bool'));
        }
        if (kind === 'int' && isScale(item)) {
            return F.select(item.id, 'default', label, value, scaleFor(item), opts('int'));
        }
        if (kind === 'int' || kind === 'number') {
            var numberOpts = opts('number');
            numberOpts.step = kind === 'int' || (item.config && item.config.integer_only) ? 1 : 'any';
            return F.number(item.id, 'default', label, value, numberOpts);
        }
        if (kind === 'date' || kind === 'time' || kind === 'datetime') {
            var dateOpts = opts('string');
            dateOpts.inputType = kind === 'datetime' ? 'datetime-local' : kind;
            return F.text(item.id, 'default', label, value, dateOpts);
        }
        if (kind === 'textarea') return F.textarea(item.id, 'default', label, value, opts('string'));
        return F.text(item.id, 'default', label, value, opts('string'));
    }

    /** Store the value of a default control (single control or one box of the checkbox group). */
    function apply(item, control, card) {
        var before = JSON.stringify(item.default);
        if (control.getAttribute('data-df-field') === 'default-multi') {
            var boxes = card.querySelectorAll('input[data-df-field="default-multi"]');
            var picked = Array.prototype.filter.call(boxes, function (box) { return box.checked; }).map(function (box) {
                return box.getAttribute('data-df-value');
            });
            item.default = picked.length ? picked : null;
            return JSON.stringify(item.default) !== before;
        }
        var raw = control.value;
        var parse = control.getAttribute('data-df-parse');
        if (raw === '') item.default = null;
        else if (parse === 'bool') item.default = raw === 'true';
        else if (parse === 'int' || parse === 'number') {
            var parsed = Number(raw);
            item.default = Number.isFinite(parsed) ? parsed : null;
        } else item.default = raw;
        return JSON.stringify(item.default) !== before;
    }

    /** Keep the option labels of a default select in step while an option is renamed (no re-render). */
    function renameChoice(card, optionId, label) {
        var select = card ? card.querySelector('select[data-df-field="default"]') : null;
        var boxes = card ? card.querySelectorAll('input[data-df-field="default-multi"]') : [];
        if (select) {
            Array.prototype.forEach.call(select.options, function (option) {
                if (option.value === optionId) option.textContent = label;
            });
        }
        Array.prototype.forEach.call(boxes, function (box) {
            var text = box.getAttribute('data-df-value') === optionId ? card.querySelector('label[for="' + box.id + '"]') : null;
            if (text) text.textContent = label;
        });
    }

    /**
     * After a type setting changed while typing (no card rebuild): rebuild the default control of a rating or
     * linear scale question, whose choices follow the scale. Returns `changed` for the caller's chain.
     */
    function afterConfig(item, spec, card, changed) {
        var current = changed && card && isScale(item) ? card.querySelector('[data-df-field="default"]') : null;
        var wrapper = current ? current.closest('.df-field') : null;
        var fresh = wrapper ? render(item, spec) : null;
        if (fresh) wrapper.replaceWith(fresh);
        return changed;
    }

    NS.defaults = {render: render, apply: apply, renameChoice: renameChoice, afterConfig: afterConfig};
})();
