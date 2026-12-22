(function () {
    'use strict';
    /**
     * Delegated listeners on the builder root (window.ITGDynamicFormBuilder.events).
     *
     * Buttons carry data-df-action (+ data-df-item, data-df-option, data-df-type); editor controls carry data-df-field.
     * Typing (input events) updates the schema without rebuilding the card, so focus and caret stay put; a select or
     * checkbox (change events) rebuilds its card because other controls may depend on it.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var BASIC_FIELDS = {label: true, help_text: true, placeholder: true, error_message: true, text: true, required: true};
    var SOURCE_FIELDS = {source: true, allow_inline_edit: true, verification_mode: true, accept_account_verified: true};

    function titleOf(app, id) {
        var index = app.store.indexOf(id);
        return index < 0 ? '' : NS.card.titleOf(app.store.items()[index], app.store.specOf(app.store.items()[index]), NS.list.layout(app)[index]);
    }

    var firstFocusKeys = function (id) { return [id + '|label', id + '|text', id + '|card']; };

    var ACTIONS = {
        add: function (app, id, button) {
            var item = app.store.add(button.getAttribute('data-df-type'), app.ui.activeId, app.prefersLinked());
            if (!item) return;
            app.ui.expanded.add(item.id);
            app.ui.activeId = item.id;
            NS.reorder.expandGroupOf(app, item.id);
            app.commit({structure: true, focus: firstFocusKeys(item.id)});
            NS.util.announce(app, 'Added ' + (app.store.specOf(item).label || item.type) + ' as item ' + (app.store.indexOf(item.id) + 1) + '.');
        },
        toggle: function (app, id) {
            if (app.ui.expanded.has(id)) app.ui.expanded.delete(id);
            else app.ui.expanded.add(id);
            NS.list.renderCard(app, id, id + '|toggle');
        },
        'toggle-group': function (app, id) {
            if (app.ui.collapsedGroups.has(id)) app.ui.collapsedGroups.delete(id);
            else app.ui.collapsedGroups.add(id);
            NS.list.render(app, id + '|toggle-group');
            NS.util.announce(app, app.ui.collapsedGroups.has(id) ? 'Group collapsed.' : 'Group expanded.');
        },
        'move-up': function (app, id) { NS.reorder.moveBy(app, id, -1, id + '|move-up'); },
        'move-down': function (app, id) { NS.reorder.moveBy(app, id, 1, id + '|move-down'); },
        duplicate: function (app, id) {
            // A section or page break is copied after its group, so the copy does not take over the items below it.
            var copy = app.store.duplicate(id, NS.reorder.groupEnd(app, id));
            if (!copy) return;
            app.ui.expanded.add(copy.id);
            app.ui.activeId = copy.id;
            NS.reorder.expandGroupOf(app, copy.id);
            app.commit({structure: true, focus: firstFocusKeys(copy.id)});
            NS.util.announce(app, 'Duplicated item ' + (app.store.indexOf(id) + 1) + ' as item ' + (app.store.indexOf(copy.id) + 1) + '.');
        },
        delete: function (app, id) {
            var previous = app.ui.confirmDelete;
            app.ui.confirmDelete = id;
            if (previous && previous !== id) NS.list.renderCard(app, previous);
            NS.list.renderCard(app, id, id + '|delete-cancel');
        },
        'delete-cancel': function (app, id) {
            app.ui.confirmDelete = null;
            NS.list.renderCard(app, id, id + '|delete');
        },
        'delete-confirm': function (app, id) {
            var title = titleOf(app, id);
            var index = app.store.remove(id);
            if (index < 0) return;
            app.ui.confirmDelete = null;
            app.ui.expanded.delete(id);
            app.ui.collapsedGroups.delete(id);
            if (app.ui.activeId === id) app.ui.activeId = null;
            delete app.serverErrors[id];
            var items = app.store.items();
            var neighbour = items[index] || items[index - 1];
            app.commit({structure: true, focus: neighbour ? [neighbour.id + '|card'] : ['palette|' + (app.store.fieldTypes()[0] || {}).type]});
            NS.util.announce(app, 'Deleted \u201c' + title + '\u201d.');
        },
        'option-add': function (app, id) {
            var item = app.store.get(id);
            if (!item) return;
            var option = NS.options.add(app.store, item, null);
            app.commit({edited: id, card: id, focus: id + '|option|' + option.id});
            selectFocused();
            NS.util.announce(app, 'Option added.');
        },
        'option-remove': function (app, id, button) {
            var item = app.store.get(id);
            var index = item ? NS.options.remove(item, button.getAttribute('data-df-option')) : -1;
            if (index < 0) return;
            var options = item.config.options;
            var next = options[index] || options[index - 1];
            app.commit({edited: id, card: id, focus: next ? id + '|option|' + next.id : id + '|option-add'});
            NS.util.announce(app, 'Option removed.');
        },
        'option-up': function (app, id, button) { moveOption(app, id, button, -1); },
        'option-down': function (app, id, button) { moveOption(app, id, button, 1); },
        goto: function (app, id) {
            var contexts = NS.list.layout(app);
            var ctx = contexts[app.store.indexOf(id)];
            if (!ctx) return;
            if (ctx.groupId) app.ui.collapsedGroups.delete(ctx.groupId);
            app.ui.expanded.add(id);
            NS.list.render(app, id + '|card');
        },
    };

    function moveOption(app, id, button, delta) {
        var item = app.store.get(id);
        var optionId = button.getAttribute('data-df-option');
        var target = item ? NS.options.move(item, optionId, delta) : -1;
        if (target < 0) return;
        var action = delta < 0 ? 'option-up' : 'option-down';
        app.commit({edited: id, card: id, focus: [id + '|' + action + '|' + optionId, id + '|option|' + optionId]});
        NS.util.announce(app, 'Option moved to position ' + (target + 1) + '.');
    }

    function selectFocused() {
        if (document.activeElement && typeof document.activeElement.select === 'function') document.activeElement.select();
    }

    function applyControl(app, control, item, card) {
        var field = control.getAttribute('data-df-field');
        if (BASIC_FIELDS[field]) return NS.editor.applyBasic(item, control);
        if (SOURCE_FIELDS[field]) return NS.source.apply(item, app.store.specOf(item), control);
        if (field === 'type') return app.store.changeType(item.id, control.value);
        if (field === 'config') return NS.defaults.afterConfig(item, app.store.specOf(item), card, NS.configInputs.apply(item, control, card));
        if (field === 'default' || field === 'default-multi') return NS.defaults.apply(item, control, card);
        if (field === 'option-label') {
            var changed = NS.options.rename(item, control.getAttribute('data-df-option'), control.value);
            if (changed) NS.defaults.renameChoice(card, control.getAttribute('data-df-option'), control.value);
            return changed;
        }
        return false;
    }

    function onControl(app, event) {
        var control = event.target;
        if (app.config.readOnly || !control.getAttribute || !control.getAttribute('data-df-field')) return;
        var item = app.store.get(control.getAttribute('data-df-item'));
        if (!item) return;
        var toggle = control.tagName === 'SELECT' || control.type === 'checkbox';
        // Selects and checkboxes are applied on change (and rebuild their card); everything else while typing.
        if ((event.type === 'input') === toggle) return;
        if (!applyControl(app, control, item, control.closest('[data-df-card]'))) return;
        app.commit({edited: item.id, card: toggle ? item.id : null});
    }

    function onClick(app, event) {
        var button = event.target.closest ? event.target.closest('[data-df-action]') : null;
        if (!button || !app.root.contains(button) || button.disabled) return;
        var handler = ACTIONS[button.getAttribute('data-df-action')];
        if (!handler || (app.config.readOnly && ['toggle', 'toggle-group', 'goto'].indexOf(button.getAttribute('data-df-action')) < 0)) return;
        event.preventDefault();
        handler(app, button.getAttribute('data-df-item'), button);
    }

    function onKeydown(app, event) {
        var target = event.target;
        if (event.altKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown') && !app.config.readOnly) {
            var card = target.closest ? target.closest('[data-df-card]') : null;
            var onCard = card && (target === card || (target.tagName === 'BUTTON' && target.closest('.df-card__header')));
            if (!onCard) return;
            event.preventDefault();
            var id = card.getAttribute('data-df-card');
            NS.reorder.moveBy(app, id, event.key === 'ArrowUp' ? -1 : 1, target.getAttribute('data-df-focus-key') || id + '|card');
            return;
        }
        if (event.key === 'Escape' && app.ui.confirmDelete) {
            event.preventDefault();
            ACTIONS['delete-cancel'](app, app.ui.confirmDelete);
            return;
        }
        if (event.key !== 'Enter' || event.isComposing || target.tagName !== 'INPUT' || ['checkbox', 'button'].indexOf(target.type) >= 0) return;
        // Enter must not submit the admin form; in an option it adds the next option.
        event.preventDefault();
        if (target.getAttribute('data-df-field') !== 'option-label' || app.config.readOnly) return;
        var item = app.store.get(target.getAttribute('data-df-item'));
        if (!item) return;
        var option = NS.options.add(app.store, item, target.getAttribute('data-df-option'));
        app.commit({edited: item.id, card: item.id, focus: item.id + '|option|' + option.id});
        selectFocused();
    }

    function onFocusin(app, event) {
        var card = event.target.closest ? event.target.closest('[data-df-card]') : null;
        if (!card || app.ui.activeId === card.getAttribute('data-df-card')) return;
        app.ui.activeId = card.getAttribute('data-df-card');
        NS.palette.refreshHint(app);
    }

    function attach(app) {
        app.listen(app.root, 'click', function (event) { onClick(app, event); });
        app.listen(app.root, 'input', function (event) { onControl(app, event); });
        app.listen(app.root, 'change', function (event) { onControl(app, event); });
        app.listen(app.root, 'keydown', function (event) { onKeydown(app, event); });
        app.listen(app.root, 'focusin', function (event) { onFocusin(app, event); });
    }

    NS.events = {attach: attach, actions: ACTIONS};
})();
