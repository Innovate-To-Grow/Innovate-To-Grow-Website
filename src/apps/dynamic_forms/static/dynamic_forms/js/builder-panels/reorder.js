(function () {
    'use strict';
    /**
     * Reordering (window.ITGDynamicFormBuilder.reorder): Move up / Move down buttons, Alt+ArrowUp / Alt+ArrowDown on a
     * focused card, and HTML5 drag and drop from a card's handle with a visible drop line. Focus follows the moved
     * card and the new position is announced. A card moved into a collapsed group expands that group.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function expandGroupOf(app, id) {
        var ctx = NS.list.layout(app)[app.store.indexOf(id)];
        if (ctx && ctx.groupId) app.ui.collapsedGroups.delete(ctx.groupId);
    }

    /**
     * Show the moved item and what it now touches: its own group, and for a section or page break also its own
     * members and the group above it (which takes over the items the break moved past).
     */
    function revealAround(app, id) {
        var items = app.store.items();
        var index = app.store.indexOf(id);
        expandGroupOf(app, id);
        if (items[index].type !== 'section' && items[index].type !== 'page_break') return;
        app.ui.collapsedGroups.delete(id);
        var before = items[index - 1];
        if (!before) return;
        app.ui.collapsedGroups.delete(before.id);
        expandGroupOf(app, before.id);
    }

    /** For a section or page break: the index right after its group (undefined for other items). */
    function groupEnd(app, id) {
        var items = app.store.items();
        var index = app.store.indexOf(id);
        if (index < 0 || (items[index].type !== 'section' && items[index].type !== 'page_break')) return undefined;
        var end = index + 1;
        while (end < items.length && items[end].type !== 'section' && items[end].type !== 'page_break') end += 1;
        return end;
    }

    /** Move item `id` so that it ends at `toIndex`; focus `focusKey` (or the card) afterwards. */
    function moveTo(app, id, toIndex, focusKey) {
        var from = app.store.indexOf(id);
        if (from < 0) return false;
        var to = app.store.move(id, toIndex);
        if (to < 0 || to === from) return false;
        revealAround(app, id);
        app.commit({structure: true, focus: [focusKey, id + '|card']});
        var items = app.store.items();
        var title = NS.card.titleOf(items[to], app.store.specOf(items[to]), NS.list.layout(app)[to]);
        NS.util.announce(app, 'Moved \u201c' + title + '\u201d to position ' + (to + 1) + ' of ' + items.length + '.');
        return true;
    }

    function moveBy(app, id, delta, focusKey) {
        var from = app.store.indexOf(id);
        var to = from + delta;
        if (from < 0 || to < 0 || to >= app.store.items().length) return false;
        return moveTo(app, id, to, focusKey);
    }

    function visibleCards(list) {
        return Array.prototype.filter.call(list.querySelectorAll('[data-df-card]'), function (card) { return !card.hidden; });
    }

    /** The card a drop would land next to, and whether before or after it. */
    function locate(list, target, clientY) {
        var card = target && target.closest ? target.closest('[data-df-card]') : null;
        if (card && list.contains(card) && !card.hidden) {
            var rect = card.getBoundingClientRect();
            return {card: card, position: clientY < rect.top + rect.height / 2 ? 'before' : 'after'};
        }
        var cards = visibleCards(list);
        for (var index = 0; index < cards.length; index += 1) {
            var box = cards[index].getBoundingClientRect();
            if (clientY < box.top + box.height / 2) return {card: cards[index], position: 'before'};
        }
        return cards.length ? {card: cards[cards.length - 1], position: 'after'} : null;
    }

    function attach(app) {
        if (app.config.readOnly) return;
        var list = app.listNode;
        var drag = {id: null, drop: null};

        function clearIndicator() {
            if (drag.drop) drag.drop.card.classList.remove('df-drop-before', 'df-drop-after');
            drag.drop = null;
        }

        function finish() {
            clearIndicator();
            Array.prototype.forEach.call(list.querySelectorAll('.is-dragging'), function (card) { card.classList.remove('is-dragging'); });
            list.classList.remove('is-drag-active');
            drag.id = null;
        }

        app.listen(list, 'dragstart', function (event) {
            var handle = event.target && event.target.closest ? event.target.closest('[data-df-drag-handle]') : null;
            if (!handle) return;
            var card = handle.closest('[data-df-card]');
            drag.id = handle.getAttribute('data-df-drag-handle');
            card.classList.add('is-dragging');
            list.classList.add('is-drag-active');
            if (event.dataTransfer) {
                event.dataTransfer.effectAllowed = 'move';
                event.dataTransfer.setData('text/plain', drag.id);
                if (typeof event.dataTransfer.setDragImage === 'function') event.dataTransfer.setDragImage(card, 16, 16);
            }
        });
        app.listen(list, 'dragover', function (event) {
            if (!drag.id) return;
            event.preventDefault();
            if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
            var drop = locate(list, event.target, event.clientY);
            if (drop && drop.card.getAttribute('data-df-card') === drag.id) drop = null;
            if (drop && drag.drop && drop.card === drag.drop.card && drop.position === drag.drop.position) return;
            clearIndicator();
            if (!drop) return;
            drop.card.classList.add('df-drop-' + drop.position);
            drag.drop = drop;
        });
        app.listen(list, 'dragleave', function (event) {
            if (drag.id && (!event.relatedTarget || !list.contains(event.relatedTarget))) clearIndicator();
        });
        app.listen(list, 'drop', function (event) {
            if (!drag.id) return;
            event.preventDefault();
            var id = drag.id;
            var drop = drag.drop || locate(list, event.target, event.clientY);
            finish();
            if (!drop || drop.card.getAttribute('data-df-card') === id) return;
            var from = app.store.indexOf(id);
            var to = app.store.indexOf(drop.card.getAttribute('data-df-card')) + (drop.position === 'after' ? 1 : 0);
            moveTo(app, id, from < to ? to - 1 : to, id + '|card');
        });
        app.listen(list, 'dragend', finish);
    }

    NS.reorder = {attach: attach, moveBy: moveBy, moveTo: moveTo, expandGroupOf: expandGroupOf, groupEnd: groupEnd};
})();
