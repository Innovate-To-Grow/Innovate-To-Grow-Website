(function () {
    'use strict';
    /**
     * The builder layout and card list (window.ITGDynamicFormBuilder.list).
     *
     * Items stay one flat ordered list (the schema order). A section or page break starts a visual group: the cards
     * after it, up to the next section or page break, are indented under it and hidden while the group is collapsed.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function mount(app) {
        var el = NS.util.el;
        var readOnly = Boolean(app.config.readOnly);
        app.root.classList.add('df-builder');
        app.root.classList.toggle('df-builder--readonly', readOnly);
        app.listNode = el('div', {className: 'df-list', role: 'list', 'aria-label': 'Form items', 'data-df-list': ''});
        var main = el('div', {className: 'df-layout__main'}, [
            el('p', {className: 'df-empty', 'data-df-empty': '', hidden: true, text: readOnly
                ? 'This form has no questions yet.' : 'No questions yet. Add the first one from \u201cAdd an item\u201d.'}),
            app.listNode,
        ]);
        app.root.replaceChildren(
            el('div', {className: 'df-toolbar'}, [
                el('p', {className: 'df-toolbar__count', 'data-df-count': ''}),
                el('p', {className: 'df-toolbar__status', role: 'status', 'data-df-dirty-indicator': ''}),
                readOnly ? el('p', {className: 'df-note', text: 'Read only: you can view the questions but not change them.'}) : null,
            ]),
            el('div', {className: 'df-summary', 'data-df-summary': '', tabindex: '-1', hidden: true}),
            el('div', {className: 'df-visually-hidden', 'aria-live': 'polite', 'data-df-live': ''}),
            el('div', {className: 'df-layout'}, [main, readOnly ? null : NS.palette.render(app)])
        );
    }

    /** Position, grouping and visibility of every item, in order. */
    function layout(app) {
        var items = app.store.items();
        var contexts = [];
        var group = null;
        var pageNumber = 1;
        items.forEach(function (item, index) {
            var ctx = {index: index, total: items.length, pageNumber: pageNumber};
            if (item.type === 'section' || item.type === 'page_break') {
                if (item.type === 'page_break') ctx.pageNumber = pageNumber += 1;
                ctx.groupStart = true;
                ctx.groupCollapsed = app.ui.collapsedGroups.has(item.id);
                ctx.memberCount = 0;
                group = ctx;
            } else if (group) {
                ctx.grouped = true;
                ctx.groupId = items[group.index].id;
                ctx.hidden = group.groupCollapsed;
                group.memberCount += 1;
            }
            ctx.expanded = app.ui.expanded.has(item.id);
            ctx.confirming = app.ui.confirmDelete === item.id;
            contexts.push(ctx);
        });
        return contexts;
    }

    function focusFirst(app, keys) {
        var list = (Array.isArray(keys) ? keys : [keys]).filter(Boolean);
        for (var index = 0; index < list.length; index += 1) {
            if (NS.util.restoreFocus(app.root, {key: list[index]})) return true;
        }
        return false;
    }

    /** Rebuild every card. `focusKeys` (one key or a list tried in order) wins over the focus before the render. */
    function render(app, focusKeys) {
        var saved = NS.util.captureFocus(app.root);
        var items = app.store.items();
        var contexts = layout(app);
        var cards = items.map(function (item, index) { return NS.card.render(app, item, contexts[index]); });
        app.listNode.replaceChildren.apply(app.listNode, cards);
        app.root.querySelector('[data-df-empty]').hidden = items.length > 0;
        app.renderedIssues = {};
        items.forEach(function (item) { app.renderedIssues[item.id] = issueSignature(app, item); });
        if (!focusFirst(app, focusKeys)) NS.util.restoreFocus(app.root, saved);
        refreshMeta(app);
    }

    function cardNode(app, id) {
        var nodes = app.listNode.children;
        for (var index = 0; index < nodes.length; index += 1) {
            if (nodes[index].getAttribute('data-df-card') === id) return nodes[index];
        }
        return null;
    }

    /** Rebuild one card in place (its group context is unchanged by edits inside it). */
    function renderCard(app, id, focusKeys) {
        var index = app.store.indexOf(id);
        var current = cardNode(app, id);
        if (index < 0 || !current) return render(app, focusKeys);
        var saved = NS.util.captureFocus(app.root);
        var replacement = NS.card.render(app, app.store.items()[index], layout(app)[index]);
        current.replaceWith(replacement);
        if (!focusFirst(app, focusKeys)) NS.util.restoreFocus(app.root, saved);
        if (app.renderedIssues) app.renderedIssues[id] = issueSignature(app, app.store.items()[index]);
        refreshMeta(app);
    }

    function issueSignature(app, item) {
        return JSON.stringify([app.issues.byId[item.id] || [], app.serverErrors[item.id] || [], item.label, item.text,
            item.required, item.source, item.verification]);
    }

    /** Update badges, error lists, titles and the summary after a change (no rebuild). */
    function refreshIssues(app) {
        var rendered = app.renderedIssues || (app.renderedIssues = {});
        app.store.items().forEach(function (item) {
            var signature = issueSignature(app, item);
            if (rendered[item.id] === signature) return;
            rendered[item.id] = signature;
            NS.card.refresh(app, item, cardNode(app, item.id));
        });
        NS.summary.render(app);
    }

    function refreshMeta(app) {
        var items = app.store.items();
        var questions = items.filter(function (item) { return !app.store.isLayout(item); }).length;
        var count = app.root.querySelector('[data-df-count]');
        if (count) {
            count.textContent = items.length
                ? NS.util.plural(questions, 'question') + ', ' + NS.util.plural(items.length - questions, 'layout item')
                : 'No items yet';
        }
        NS.palette.refreshHint(app);
    }

    NS.list = {mount: mount, layout: layout, render: render, renderCard: renderCard, refreshIssues: refreshIssues, cardNode: cardNode};
})();
