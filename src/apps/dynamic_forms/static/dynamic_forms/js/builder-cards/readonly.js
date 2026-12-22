(function () {
    'use strict';
    /**
     * Read-only details of an item (window.ITGDynamicFormBuilder.readonly), used when the admin may view the form
     * design but lacks the edit capability: plain text, no controls.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function describeValue(field, value) {
        if (value === undefined || value === null || value === '') return '';
        if (field && field.kind === 'bool') return value ? 'Yes' : 'No';
        if (field && field.kind === 'options') return '';
        if (Array.isArray(value)) return value.join(', ');
        if (typeof value === 'object') return JSON.stringify(value);
        if (field && field.kind === 'select') {
            var match = NS.configInputs.choicesOf(field).filter(function (choice) { return choice[0] === value; })[0];
            if (match) return match[1];
        }
        return String(value);
    }

    function describeDefault(item) {
        var value = item.default;
        if (value === null || value === undefined || value === '' || item.source === 'member_profile') return '';
        var options = item.config && Array.isArray(item.config.options) ? item.config.options : [];
        var labelOf = function (id) {
            var option = options.filter(function (entry) { return entry.id === id; })[0];
            return option ? option.label : id;
        };
        if (Array.isArray(value)) return value.map(labelOf).join(', ');
        if (typeof value === 'boolean') return value ? 'Yes' : 'No';
        return options.length ? labelOf(value) : String(value);
    }

    function rows(app, item, spec) {
        var list = [];
        var add = function (term, description) {
            if (description !== '' && description !== null && description !== undefined) list.push([term, String(description)]);
        };
        if (!spec || spec.category === 'layout') {
            add('Title', item.label);
            add('Text', item.text);
            return list;
        }
        add('Answer type', spec.label || item.type);
        add('Required', item.required ? 'Yes' : 'No');
        add('Help text', item.help_text);
        if (item.source !== 'member_profile') add('Placeholder', item.placeholder);
        if (spec.supports_source && spec.profile_field) {
            add('Source', item.source === 'member_profile' ? 'Member profile' : 'User input');
            if (item.source === 'member_profile') add('Allow inline edit', item.account && item.account.allow_inline_edit === false ? 'No' : 'Yes');
        }
        if (spec.supports_verification) {
            var verification = item.verification || {};
            add('Verification', verification.mode === 'required' ? 'Required' : 'Not required');
            if (verification.mode === 'required') add('Accept previously verified contacts', verification.accept_account_verified === false ? 'No' : 'Yes');
        }
        (spec.config || []).forEach(function (field) {
            add(field.label || field.key, describeValue(field, (item.config || {})[field.key]));
        });
        add('Default answer', describeDefault(item));
        add('Custom error message', item.error_message);
        return list;
    }

    function optionList(item) {
        var options = item.config && Array.isArray(item.config.options) ? item.config.options : [];
        if (!options.length) return null;
        var el = NS.util.el;
        return el('div', {className: 'df-readonly__options'}, [
            el('p', {className: 'df-field__label', text: 'Options'}),
            el('ol', {className: 'df-readonly__list'}, options.map(function (option) {
                return el('li', {}, [option.label || '', ' ', el('code', {className: 'df-option__id', text: option.id})]);
            })),
        ]);
    }

    function render(app, item) {
        var el = NS.util.el;
        var spec = app.store.specOf(item);
        var details = rows(app, item, spec);
        var children = [];
        details.forEach(function (row) {
            children.push(el('dt', {text: row[0]}));
            children.push(el('dd', {text: row[1]}));
        });
        return el('div', {className: 'df-editor df-readonly'}, [
            details.length ? el('dl', {className: 'df-readonly__details'}, children) : NS.fields.note('Nothing to configure.'),
            optionList(item),
        ]);
    }

    NS.readonly = {render: render};
})();
