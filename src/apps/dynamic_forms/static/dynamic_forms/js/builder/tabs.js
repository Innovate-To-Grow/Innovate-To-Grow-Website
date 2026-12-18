(function () {
    'use strict';
    /**
     * Builder page tabs (window.ITGDynamicFormBuilder.tabs).
     *
     * Buttons [data-df-tab="<name>"] switch panels [data-df-panel="<name>"] (questions, settings, responses, preview)
     * with ARIA tabs semantics: roving tabindex, Arrow/Home/End keys, aria-selected, aria-controls/labelledby and
     * the `hidden` attribute on inactive panels. The active tab is kept in location.hash as #df-tab-<name> and in
     * sessionStorage for this page (the admin form posts to a URL without the hash), so a reload or a save opens the
     * same tab. A panel holding Django form errors (.errorlist, .errors, [aria-invalid="true"], [data-df-has-errors])
     * marks its tab and is opened first after a failed save. Each switch dispatches `df:tabchange` ({detail: {tab}}).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var HASH_PREFIX = '#df-tab-';
    var MEMORY_PREFIX = 'itg-dynamic-form-tab:';
    var ERROR_SELECTOR = '.errorlist, .errors, [aria-invalid="true"], [data-df-has-errors]';

    function nameOf(button) {
        return button.getAttribute('data-df-tab');
    }

    function hashTab() {
        var hash = window.location.hash || '';
        return hash.indexOf(HASH_PREFIX) === 0 ? decodeURIComponent(hash.slice(HASH_PREFIX.length)) : '';
    }

    function writeHash(name) {
        var hash = HASH_PREFIX + encodeURIComponent(name);
        if (window.location.hash === hash) return;
        if (window.history && typeof window.history.replaceState === 'function') {
            window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search + hash);
        } else {
            window.location.hash = hash;
        }
    }

    // sessionStorage can be unavailable (privacy settings); the hash still works then.
    function remember(name) {
        try {
            window.sessionStorage.setItem(MEMORY_PREFIX + window.location.pathname, name);
        } catch (e) { /* not remembered */ }
    }

    function recall() {
        try {
            return window.sessionStorage.getItem(MEMORY_PREFIX + window.location.pathname) || '';
        } catch (e) {
            return '';
        }
    }

    function prepare(buttons, panels) {
        var list = buttons[0].parentElement;
        if (list && !list.getAttribute('role')) list.setAttribute('role', 'tablist');
        buttons.forEach(function (button) {
            var name = nameOf(button);
            var panel = panels[name];
            button.setAttribute('role', 'tab');
            if (!button.id) button.id = 'df-tab-button-' + name;
            if (button.tagName === 'BUTTON' && !button.getAttribute('type')) button.setAttribute('type', 'button');
            if (!panel) return;
            if (!panel.id) panel.id = 'df-panel-' + name;
            button.setAttribute('aria-controls', panel.id);
            panel.setAttribute('role', 'tabpanel');
            panel.setAttribute('aria-labelledby', button.id);
            if (!panel.hasAttribute('tabindex')) panel.setAttribute('tabindex', '0');
        });
    }

    /** Show (or clear) the error mark of a tab: a class plus words for assistive technology. */
    function markButton(button, flagged) {
        var note = button.querySelector('[data-df-tab-error-note]');
        button.classList.toggle('df-tab-error', flagged);
        if (flagged && !note) {
            button.appendChild(NS.util.el('span', {className: 'df-visually-hidden', 'data-df-tab-error-note': '', text: ' (has errors)'}));
        } else if (!flagged && note) {
            note.remove();
        }
    }

    /** The tab to open: the hash, an explicit default or the remembered tab, unless only other tabs hold errors. */
    function initialTab(buttons, errorNames) {
        var names = buttons.map(nameOf);
        var marked = buttons.filter(function (button) {
            return button.getAttribute('aria-selected') === 'true' || button.hasAttribute('data-df-tab-default');
        })[0];
        var pick = [hashTab(), marked ? nameOf(marked) : '', recall()].filter(function (name) {
            return names.indexOf(name) >= 0 && (!errorNames.length || errorNames.indexOf(name) >= 0);
        })[0];
        return pick || errorNames[0] || names[0];
    }

    /**
     * Wire the tabs found in the document; returns {activate, current, flag} or null when there are none.
     * `extraErrors` names tabs with errors the DOM does not show yet (the builder's server errors).
     */
    function attach(listen, extraErrors) {
        var buttons = Array.prototype.slice.call(document.querySelectorAll('[data-df-tab]'));
        if (!buttons.length) return null;
        var panels = {};
        Array.prototype.forEach.call(document.querySelectorAll('[data-df-panel]'), function (panel) {
            panels[panel.getAttribute('data-df-panel')] = panel;
        });
        prepare(buttons, panels);
        var domErrors = {};
        var errorNames = buttons.map(nameOf).filter(function (name) {
            domErrors[name] = Boolean(panels[name] && panels[name].querySelector(ERROR_SELECTOR));
            return domErrors[name] || (extraErrors || []).indexOf(name) >= 0;
        });
        buttons.forEach(function (button) { markButton(button, errorNames.indexOf(nameOf(button)) >= 0); });
        var current = null;

        function activate(name, options) {
            var opts = options || {};
            var target = buttons.filter(function (button) { return nameOf(button) === name; })[0];
            if (!target) return;
            current = name;
            buttons.forEach(function (button) {
                var selected = button === target;
                button.setAttribute('aria-selected', selected ? 'true' : 'false');
                button.setAttribute('tabindex', selected ? '0' : '-1');
                button.classList.toggle('is-active', selected);
            });
            Object.keys(panels).forEach(function (key) { panels[key].hidden = key !== name; });
            if (opts.updateHash !== false) writeHash(name);
            remember(name);
            if (opts.focus) target.focus();
            document.dispatchEvent(new CustomEvent('df:tabchange', {detail: {tab: name}}));
        }

        /** Mark tab `name` while `hasErrors` (Django errors rendered in its panel keep it marked). */
        function flag(name, hasErrors) {
            var button = buttons.filter(function (candidate) { return nameOf(candidate) === name; })[0];
            if (button) markButton(button, Boolean(hasErrors) || Boolean(domErrors[name]));
        }

        buttons.forEach(function (button) {
            listen(button, 'click', function (event) {
                event.preventDefault();
                activate(nameOf(button));
            });
            listen(button, 'keydown', function (event) {
                var index = buttons.indexOf(button);
                var next = {ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: buttons.length - 1}[event.key];
                if (next === undefined) return;
                event.preventDefault();
                activate(nameOf(buttons[(next + buttons.length) % buttons.length]), {focus: true});
            });
        });
        listen(window, 'hashchange', function () {
            var name = hashTab();
            if (name && name !== current && panels[name]) activate(name, {updateHash: false});
        });
        var first = initialTab(buttons, errorNames);
        activate(first, {updateHash: Boolean(hashTab()) && hashTab() !== first});
        return {activate: activate, current: function () { return current; }, flag: flag};
    }

    NS.tabs = {attach: attach, HASH_PREFIX: HASH_PREFIX};
})();
