(function () {
    'use strict';
    /**
     * The issue summary above the cards (window.ITGDynamicFormBuilder.summary): form-level errors, server errors
     * that belong to no card, and one "go to" button per card with problems (it opens and focuses that card).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    /** "submission_limit" -> "Submission limit": a readable setting name; ids (with digits) stay as they are. */
    function keyLabel(key) {
        if (/\d/.test(key)) return key;
        var text = String(key).replace(/_+/g, ' ').trim();
        return text.charAt(0).toUpperCase() + text.slice(1);
    }

    /** Server errors that do not belong to a current card (form-level, settings, or unknown keys). */
    function looseServerErrors(app) {
        var messages = [];
        Object.keys(app.serverErrors).forEach(function (key) {
            if (app.store.get(key)) return;
            // Errors of a card deleted since the page loaded no longer apply.
            if (key !== '__all__' && app.initialIds.has(key)) return;
            app.serverErrors[key].forEach(function (message) {
                messages.push(key === '__all__' ? message : keyLabel(key) + ': ' + message);
            });
        });
        return messages;
    }

    function itemEntries(app) {
        var entries = [];
        var contexts = null;
        app.store.items().forEach(function (item, index) {
            var messages = (app.serverErrors[item.id] || []).concat(app.issues.byId[item.id] || []);
            if (!messages.length) return;
            contexts = contexts || NS.list.layout(app);
            var title = NS.card.titleOf(item, app.store.specOf(item), contexts[index]);
            var more = messages.length > 1 ? ' (+' + (messages.length - 1) + ' more)' : '';
            entries.push({id: item.id, count: messages.length, text: 'Item ' + (index + 1) + ' \u00b7 ' + title + ': ' + messages[0] + more});
        });
        return entries;
    }

    function render(app) {
        var node = app.root.querySelector('[data-df-summary]');
        if (!node) return;
        var el = NS.util.el;
        var general = (app.loadErrors || []).concat(app.issues.global, looseServerErrors(app));
        var entries = itemEntries(app);
        var total = general.length + entries.reduce(function (sum, entry) { return sum + entry.count; }, 0);
        node.hidden = total === 0;
        if (app.tabs && app.panelName) app.tabs.flag(app.panelName, total > 0);
        node.setAttribute('data-df-issue-count', String(total));
        if (!total) {
            node.replaceChildren();
            return;
        }
        node.replaceChildren(
            el('p', {className: 'df-summary__title', id: 'df-summary-title', text: NS.util.plural(total, 'issue') + ' to fix'}),
            el('ul', {className: 'df-summary__list', 'aria-labelledby': 'df-summary-title'}, general.map(function (message) {
                return el('li', {className: 'df-summary__item', text: message});
            }).concat(entries.map(function (entry) {
                return el('li', {className: 'df-summary__item'}, [el('button', {
                    type: 'button',
                    className: 'df-link-button',
                    'data-df-action': 'goto',
                    'data-df-item': entry.id,
                    'data-df-focus-key': 'summary|' + entry.id,
                    text: entry.text,
                })]);
            })))
        );
    }

    NS.summary = {render: render};
})();
