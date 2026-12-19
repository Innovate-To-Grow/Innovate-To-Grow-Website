(function () {
    'use strict';
    /**
     * Dynamic form builder: shared DOM and value helpers (window.ITGDynamicFormBuilder.util).
     *
     * The builder is a set of classic scripts that each add one part to the ITGDynamicFormBuilder namespace;
     * builder/boot.js (loaded last) starts it. Markup is built with createElement + textContent only, so labels
     * typed by admins are never parsed as HTML, and every listener is attached with addEventListener (CSP-safe).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var PROPERTY_KEYS = {checked: true, disabled: true, hidden: true, selected: true};

    /**
     * Create an element. `props` keys: `text` (textContent), `className`, `value` (set after the children so a
     * <select> keeps it), `checked`/`disabled`/`hidden`/`selected` (properties) and any attribute name.
     * null, undefined and false values are skipped; true becomes an empty attribute.
     */
    function el(tag, props, children) {
        var node = document.createElement(tag);
        var settings = props || {};
        Object.keys(settings).forEach(function (key) {
            var value = settings[key];
            if (value === undefined || value === null || value === false || key === 'value') return;
            if (key === 'text') node.textContent = String(value);
            else if (key === 'className') node.className = value;
            else if (PROPERTY_KEYS[key]) node[key] = Boolean(value);
            else node.setAttribute(key, value === true ? '' : String(value));
        });
        (children || []).forEach(function (child) {
            if (child === null || child === undefined || child === false) return;
            node.appendChild(typeof child === 'string' ? document.createTextNode(child) : child);
        });
        if (settings.value !== undefined && settings.value !== null) node.value = String(settings.value);
        return node;
    }

    /** `length` lower-case hex characters from crypto.getRandomValues (Math.random only if crypto is missing). */
    function randomHex(length) {
        var bytes = new Uint8Array(Math.ceil(length / 2));
        if (window.crypto && typeof window.crypto.getRandomValues === 'function') {
            window.crypto.getRandomValues(bytes);
        } else {
            for (var index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256);
        }
        return Array.from(bytes, function (value) {
            return value.toString(16).padStart(2, '0');
        }).join('').slice(0, length);
    }

    function hasSecureRandom() {
        return Boolean(window.crypto && typeof window.crypto.getRandomValues === 'function');
    }

    function clone(value) {
        return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
    }

    function isPlainObject(value) {
        return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
    }

    function debounce(fn, wait) {
        var timer = null;
        function debounced() {
            if (timer) clearTimeout(timer);
            timer = setTimeout(function () {
                timer = null;
                fn();
            }, wait);
        }
        debounced.cancel = function () {
            if (timer) clearTimeout(timer);
            timer = null;
        };
        return debounced;
    }

    function plural(count, singular, pluralWord) {
        return count + ' ' + (count === 1 ? singular : pluralWord || singular + 's');
    }

    function trim(value) {
        return typeof value === 'string' ? value.trim() : '';
    }

    /** Announce `message` through the builder's polite live region. */
    function announce(app, message) {
        var region = app && app.root ? app.root.querySelector('[data-df-live]') : null;
        if (!region) return;
        // Alternate a trailing no-break space so an identical message is still a change screen readers announce.
        region.textContent = region.textContent === message ? message + '\u00a0' : message;
    }

    /** An identifier of the focused control that survives a re-render: its data-df-focus-key and caret. */
    function captureFocus(root) {
        var active = document.activeElement;
        if (!active || !root.contains(active)) return null;
        var key = active.getAttribute('data-df-focus-key');
        if (!key) return null;
        var saved = {key: key, start: null, end: null};
        try {
            saved.start = active.selectionStart;
            saved.end = active.selectionEnd;
        } catch (e) {
            // Inputs such as checkboxes have no selection.
        }
        return saved;
    }

    function findByFocusKey(root, key) {
        var nodes = root.querySelectorAll('[data-df-focus-key]');
        for (var index = 0; index < nodes.length; index += 1) {
            if (nodes[index].getAttribute('data-df-focus-key') === key) return nodes[index];
        }
        return null;
    }

    function restoreFocus(root, saved) {
        if (!saved) return false;
        var target = findByFocusKey(root, saved.key);
        if (!target || target.disabled) return false;
        target.focus();
        if (typeof saved.start === 'number' && typeof target.setSelectionRange === 'function') {
            try {
                target.setSelectionRange(saved.start, saved.end);
            } catch (e) {
                // Number and date inputs refuse selection ranges.
            }
        }
        return true;
    }

    NS.util = {
        el: el,
        randomHex: randomHex,
        hasSecureRandom: hasSecureRandom,
        clone: clone,
        isPlainObject: isPlainObject,
        debounce: debounce,
        plural: plural,
        trim: trim,
        announce: announce,
        captureFocus: captureFocus,
        findByFocusKey: findByFocusKey,
        restoreFocus: restoreFocus,
    };
})();
