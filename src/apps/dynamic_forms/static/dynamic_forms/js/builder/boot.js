(function () {
    'use strict';
    /**
     * Starts the dynamic form builder (window.ITGDynamicFormBuilder.init / destroy). Load this file LAST, after
     * builder/*.js, builder-cards/*.js and builder-panels/*.js (see the load order in the admin template).
     *
     * Reads window.DYNAMIC_FORM_BUILDER = {schemaTextareaId, settingsTextareaId, rootId, fieldTypes, errors, readOnly,
     * preview: {frontendUrl, path, formSlug, title, description, accessMode, settings, ...}, idPrefix, reservedIds?,
     * previewRootId?, unsaved?}. Every change is serialized as {"items": [...]} into the schema textarea at once.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});

    function normalizeErrors(errors) {
        var result = {};
        if (!NS.util.isPlainObject(errors)) return result;
        Object.keys(errors).forEach(function (key) {
            var value = errors[key];
            var list = (Array.isArray(value) ? value : [value]).filter(function (message) {
                return typeof message === 'string' && message;
            });
            if (list.length) result[key] = list;
        });
        return result;
    }

    function createApp(config, root, cleanups) {
        var textarea = document.getElementById(config.schemaTextareaId || 'id_draft_schema');
        var store = NS.createStore(config, textarea);
        var app = {
            config: config,
            root: root,
            textarea: textarea,
            store: store,
            cleanups: cleanups,
            ui: {expanded: new Set(), collapsedGroups: new Set(), confirmDelete: null, activeId: null},
            serverErrors: normalizeErrors(config.errors),
            initialIds: new Set(store.items().map(function (item) { return item.id; })),
            loadErrors: store.parseError ? [store.parseError] : [],
            issues: null,
        };
        app.listen = function (target, type, handler) {
            target.addEventListener(type, handler);
            cleanups.push(function () { target.removeEventListener(type, handler); });
        };
        /** The access mode in the admin form (select or radios named access_mode), else the one the page loaded with. */
        app.accessMode = function () {
            var form = textarea ? textarea.form : root.closest('form');
            var control = form && form.elements ? form.elements.namedItem('access_mode') : null;
            if (control && typeof control.value === 'string' && control.value) return control.value;
            return (config.preview && config.preview.accessMode) || 'public';
        };
        app.prefersLinked = function () {
            return NS.source.isLinkedAccess(app.accessMode());
        };
        /**
         * Apply the consequences of a change: serialize, validate, re-render (opts.structure: every card; opts.card:
         * that card), refresh issues, dirty state and preview. opts.edited drops that item's (now stale) server errors.
         */
        app.commit = function (opts) {
            var o = opts || {};
            if (o.edited) delete app.serverErrors[o.edited];
            if (textarea && !config.readOnly) textarea.value = store.serialize();
            app.issues = NS.validate.run(store, app.accessMode());
            if (o.structure) NS.list.render(app, o.focus);
            else if (o.card) NS.list.renderCard(app, o.card, o.focus);
            NS.list.refreshIssues(app);
            NS.dirty.update(app);
            NS.preview.schedule(app);
        };
        /** A Django input of the admin form changed (title, access mode, settings...). */
        app.settingsChanged = function (control) {
            app.issues = NS.validate.run(store, app.accessMode());
            if (control && control.name === 'access_mode') NS.list.render(app);
            NS.list.refreshIssues(app);
            NS.preview.schedule(app);
        };
        return app;
    }

    function destroy() {
        var instance = NS.instance;
        NS.instance = null;
        if (!instance) return;
        instance.cleanups.splice(0).reverse().forEach(function (cleanup) { cleanup(); });
    }

    function init(overrides) {
        destroy();
        var config = overrides || window.DYNAMIC_FORM_BUILDER || null;
        var cleanups = [];
        var listen = function (target, type, handler) {
            target.addEventListener(type, handler);
            cleanups.push(function () { target.removeEventListener(type, handler); });
        };
        var root = config ? document.getElementById(config.rootId || 'dynamic-form-builder') : null;
        var panel = root ? root.closest('[data-df-panel]') : null;
        var panelName = panel ? panel.getAttribute('data-df-panel') : '';
        // Server errors of the builder (a failed save) make its tab the one to open first.
        var builderErrors = panelName && Object.keys(normalizeErrors(config && config.errors)).length ? [panelName] : [];
        var tabs = NS.tabs.attach(listen, builderErrors);
        if (!root) {
            NS.instance = {cleanups: cleanups, tabs: tabs};
            return null;
        }
        var app = createApp(config, root, cleanups);
        app.tabs = tabs;
        app.panelName = panelName;
        app.issues = NS.validate.run(app.store, app.accessMode());
        Object.keys(app.serverErrors).forEach(function (key) {
            if (app.store.get(key)) app.ui.expanded.add(key);
        });
        NS.list.mount(app);
        NS.events.attach(app);
        NS.reorder.attach(app);
        NS.dirty.attach(app);
        NS.preview.attach(app);
        NS.list.render(app);
        NS.list.refreshIssues(app);
        NS.instance = app;
        return app;
    }

    NS.init = init;
    NS.destroy = destroy;

    function boot() {
        if (window.DYNAMIC_FORM_BUILDER || document.querySelector('[data-df-tab]')) init();
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
})();
