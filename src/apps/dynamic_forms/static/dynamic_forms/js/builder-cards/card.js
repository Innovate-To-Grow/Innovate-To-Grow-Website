(function () {
    'use strict';
    /**
     * One item card (window.ITGDynamicFormBuilder.card): header with drag handle, type, title, flags, issue badge and
     * actions; the error list; the delete confirmation; and, when expanded, the editor (or read-only details).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function titleOf(item, spec, ctx) {
        if (item.type === 'page_break') return 'Page ' + ctx.pageNumber;
        if (item.type === 'divider') return 'Divider';
        if (item.type === 'description') {
            var text = NS.util.trim(item.text);
            return text ? (text.length > 80 ? text.slice(0, 79) + '\u2026' : text) : 'Description';
        }
        var label = NS.util.trim(item.label);
        if (label) return label;
        return spec && spec.category === 'layout' ? 'Untitled ' + (spec.label || item.type).toLowerCase() : '(No question text)';
    }

    function flagsOf(item, spec) {
        if (!spec || spec.category === 'layout') return [];
        var flags = [];
        if (item.required) flags.push('Required');
        if (item.source === 'member_profile') flags.push('Member profile');
        if (item.verification && item.verification.mode === 'required' && spec.supports_verification) flags.push('Verified');
        return flags;
    }

    function actionButton(item, action, text, opts) {
        var o = opts || {};
        return NS.util.el('button', {
            type: 'button',
            className: 'df-button df-button--small' + (o.danger ? ' df-button--danger' : '') + (o.primary ? ' df-button--primary' : ''),
            'data-df-action': action,
            'data-df-item': item.id,
            'data-df-focus-key': item.id + '|' + action,
            'aria-expanded': o.expanded,
            'aria-controls': o.controls,
            'aria-label': o.label,
            disabled: o.disabled,
            text: text,
        });
    }

    function headerActions(app, item, ctx, bodyId) {
        var readOnly = app.config.readOnly;
        var actions = [actionButton(item, 'toggle', ctx.expanded ? (readOnly ? 'Hide details' : 'Done') : (readOnly ? 'Details' : 'Edit'), {
            expanded: ctx.expanded ? 'true' : 'false', controls: bodyId,
        })];
        if (ctx.groupStart) {
            actions.push(actionButton(item, 'toggle-group', ctx.groupCollapsed ? 'Expand group' : 'Collapse group', {
                expanded: ctx.groupCollapsed ? 'false' : 'true',
            }));
        }
        if (readOnly) return actions;
        return actions.concat([
            actionButton(item, 'move-up', 'Move up', {disabled: ctx.index === 0}),
            actionButton(item, 'move-down', 'Move down', {disabled: ctx.index === ctx.total - 1}),
            actionButton(item, 'duplicate', 'Duplicate'),
            actionButton(item, 'delete', 'Delete', {danger: true}),
        ]);
    }

    function fillIssues(container, badge, errors, serverErrors) {
        var all = (serverErrors || []).concat(errors || []);
        container.replaceChildren();
        container.hidden = !all.length;
        if (all.length) {
            container.appendChild(NS.util.el('ul', {className: 'df-card__error-list'}, all.map(function (message, index) {
                var server = index < (serverErrors || []).length;
                return NS.util.el('li', {className: server ? 'df-error df-error--server' : 'df-error', text: message});
            })));
        }
        if (badge) {
            badge.hidden = !all.length;
            badge.textContent = all.length ? NS.util.plural(all.length, 'issue') : '';
        }
    }

    function confirmBar(item, title) {
        var el = NS.util.el;
        var promptId = 'df-confirm-' + item.id;
        return el('div', {className: 'df-card__confirm', role: 'group', 'aria-labelledby': promptId}, [
            el('p', {id: promptId, className: 'df-card__confirm-text', text: 'Delete \u201c' + title + '\u201d? Saved responses keep their answers.'}),
            actionButton(item, 'delete-confirm', 'Delete', {danger: true, primary: true}),
            actionButton(item, 'delete-cancel', 'Cancel'),
        ]);
    }

    function render(app, item, ctx) {
        var el = NS.util.el;
        var spec = app.store.specOf(item);
        var title = titleOf(item, spec, ctx);
        var typeLabel = spec ? spec.label || item.type : item.type;
        var bodyId = 'df-body-' + item.id;
        var errorsId = 'df-errors-' + item.id;
        var classes = ['df-card', spec && spec.category === 'layout' ? 'df-card--layout' : 'df-card--question', 'df-card--' + item.type];
        if (ctx.groupStart) classes.push('df-card--group-start');
        if (ctx.grouped) classes.push('df-card--grouped');
        if (ctx.expanded) classes.push('is-expanded');
        var errors = (app.issues && app.issues.byId[item.id]) || [];
        var serverErrors = app.serverErrors[item.id] || [];
        var badge = el('span', {className: 'df-card__badge', 'data-df-badge-for': item.id});
        var issues = el('div', {className: 'df-card__errors', id: errorsId, 'data-df-errors-for': item.id});
        fillIssues(issues, badge, errors, serverErrors);
        var header = el('div', {className: 'df-card__header'}, [
            app.config.readOnly ? null : el('span', {
                className: 'df-card__handle', draggable: 'true', 'data-df-drag-handle': item.id, title: 'Drag to reorder', 'aria-hidden': 'true', text: '\u2807\u2807',
            }),
            el('span', {className: 'df-card__position', text: String(ctx.index + 1)}),
            el('span', {className: 'df-type-badge df-type-badge--' + (spec ? spec.category : 'unknown'), text: typeLabel}),
            el('span', {className: 'df-card__title', 'data-df-title-for': item.id, text: title}),
            el('span', {className: 'df-card__flags', 'data-df-flags-for': item.id, text: flagsOf(item, spec).join(' \u00b7 ')}),
            ctx.groupStart && ctx.groupCollapsed ? el('span', {className: 'df-card__hidden-count', text: NS.util.plural(ctx.memberCount, 'item') + ' hidden'}) : null,
            badge,
            el('div', {className: 'df-card__actions'}, headerActions(app, item, ctx, bodyId)),
        ]);
        var body = el('div', {className: 'df-card__body', id: bodyId, hidden: !ctx.expanded}, [
            ctx.expanded ? (app.config.readOnly ? NS.readonly.render(app, item) : NS.editor.render(app, item)) : null,
        ]);
        return el('div', {
            className: classes.join(' '),
            role: 'listitem',
            tabindex: '0',
            'data-df-card': item.id,
            'data-df-focus-key': item.id + '|card',
            'aria-label': 'Item ' + (ctx.index + 1) + ' of ' + ctx.total + ': ' + title + ' (' + typeLabel + ')',
            'aria-describedby': errorsId,
            'aria-keyshortcuts': app.config.readOnly ? null : 'Alt+ArrowUp Alt+ArrowDown',
            hidden: ctx.hidden,
        }, [header, issues, ctx.confirming ? confirmBar(item, title) : null, body]);
    }

    /** Refresh the title, flags, issue badge and error list of a rendered card without rebuilding it. */
    function refresh(app, item, cardNode) {
        if (!cardNode) return;
        var spec = app.store.specOf(item);
        var title = cardNode.querySelector('[data-df-title-for]');
        var flags = cardNode.querySelector('[data-df-flags-for]');
        if (title && item.type !== 'page_break') {
            var text = titleOf(item, spec, {});
            var typeLabel = spec ? spec.label || item.type : item.type;
            title.textContent = text;
            cardNode.setAttribute('aria-label', 'Item ' + (app.store.indexOf(item.id) + 1) + ' of ' + app.store.items().length
                + ': ' + text + ' (' + typeLabel + ')');
        }
        if (flags) flags.textContent = flagsOf(item, spec).join(' \u00b7 ');
        fillIssues(cardNode.querySelector('[data-df-errors-for]'), cardNode.querySelector('[data-df-badge-for]'),
            (app.issues && app.issues.byId[item.id]) || [], app.serverErrors[item.id] || []);
    }

    NS.card = {render: render, refresh: refresh, titleOf: titleOf};
})();
