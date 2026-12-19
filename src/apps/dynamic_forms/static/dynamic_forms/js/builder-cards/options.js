(function () {
    'use strict';
    /**
     * Choice option editor (window.ITGDynamicFormBuilder.options).
     *
     * Options are {id, label}. The id (`opt_` + 6 hex) is generated once and never changes when the option is
     * renamed or reordered, so answers stay linked to the option they picked. Removing an option also removes it
     * from the question's default answer.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function iconButton(item, action, option, text, label, disabled) {
        return NS.util.el('button', {
            type: 'button',
            className: 'df-icon-button' + (action === 'option-remove' ? ' df-icon-button--danger' : ''),
            'data-df-action': action,
            'data-df-item': item.id,
            'data-df-option': option.id,
            'data-df-focus-key': item.id + '|' + action + '|' + option.id,
            'aria-label': label,
            title: label,
            disabled: disabled,
            text: text,
        });
    }

    function renderRow(item, option, index, total) {
        var el = NS.util.el;
        var position = index + 1;
        var inputId = NS.fields.controlId(item.id, 'option-' + option.id);
        return el('li', {className: 'df-option', 'data-df-option-row': option.id}, [
            el('span', {className: 'df-option__marker', 'aria-hidden': 'true', text: String(position)}),
            el('input', {
                type: 'text',
                id: inputId,
                form: NS.fields.DETACHED_FORM,
                className: 'df-input df-option__input',
                maxlength: 200,
                'aria-label': 'Option ' + position + ' label',
                'data-df-item': item.id,
                'data-df-field': 'option-label',
                'data-df-option': option.id,
                'data-df-focus-key': item.id + '|option|' + option.id,
                value: option.label || '',
            }),
            el('code', {className: 'df-option__id', title: 'Stable option id', text: option.id}),
            iconButton(item, 'option-up', option, '\u2191', 'Move option ' + position + ' up', index === 0),
            iconButton(item, 'option-down', option, '\u2193', 'Move option ' + position + ' down', index === total - 1),
            iconButton(item, 'option-remove', option, '\u00d7', 'Remove option ' + position, false),
        ]);
    }

    function render(item, field) {
        var el = NS.util.el;
        var options = Array.isArray(item.config[field.key]) ? item.config[field.key] : [];
        return el('fieldset', {className: 'df-field df-options', 'data-df-options-key': field.key}, [
            el('legend', {className: 'df-field__label', text: field.label || 'Options'}),
            el('ol', {className: 'df-options__list'}, options.map(function (option, index) {
                return renderRow(item, option, index, options.length);
            })),
            el('button', {
                type: 'button',
                className: 'df-button df-button--small',
                'data-df-action': 'option-add',
                'data-df-item': item.id,
                'data-df-focus-key': item.id + '|option-add',
                text: 'Add option',
            }),
            el('p', {className: 'df-field__hint', text: 'Press Enter in an option to add the next one.'}),
        ]);
    }

    function optionsOf(item) {
        if (!item.config || !Array.isArray(item.config.options)) item.config.options = [];
        return item.config.options;
    }

    function freeLabel(options) {
        var taken = {};
        options.forEach(function (option) { taken[NS.util.trim(option.label).toLowerCase()] = true; });
        var number = options.length + 1;
        while (taken[('option ' + number)]) number += 1;
        return 'Option ' + number;
    }

    function indexOfOption(options, optionId) {
        for (var index = 0; index < options.length; index += 1) if (options[index].id === optionId) return index;
        return -1;
    }

    /** Add an option after `afterId` (or at the end) and return it. */
    function add(store, item, afterId) {
        var options = optionsOf(item);
        var option = {id: store.nextOptionId(item.id, options), label: freeLabel(options)};
        var after = afterId ? indexOfOption(options, afterId) : -1;
        options.splice(after >= 0 ? after + 1 : options.length, 0, option);
        return option;
    }

    /** Remove an option and drop it from the default answer; returns the index it had (or -1). */
    function remove(item, optionId) {
        var options = optionsOf(item);
        var index = indexOfOption(options, optionId);
        if (index < 0) return -1;
        options.splice(index, 1);
        if (item.default === optionId) item.default = null;
        if (Array.isArray(item.default)) {
            item.default = item.default.filter(function (id) { return id !== optionId; });
            if (!item.default.length) item.default = null;
        }
        return index;
    }

    /** Move an option one place up (-1) or down (+1); returns its new index or -1. */
    function move(item, optionId, delta) {
        var options = optionsOf(item);
        var index = indexOfOption(options, optionId);
        var target = index + delta;
        if (index < 0 || target < 0 || target >= options.length) return -1;
        var moved = options.splice(index, 1)[0];
        options.splice(target, 0, moved);
        return target;
    }

    function rename(item, optionId, label) {
        var options = optionsOf(item);
        var index = indexOfOption(options, optionId);
        if (index < 0) return false;
        options[index].label = label;
        return true;
    }

    NS.options = {render: render, add: add, remove: remove, move: move, rename: rename, indexOf: indexOfOption};
})();
