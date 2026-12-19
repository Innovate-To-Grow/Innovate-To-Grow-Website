(function () {
    'use strict';
    /**
     * Live preview (window.ITGDynamicFormBuilder.preview): an iframe of the frontend's block preview page
     * (preview.frontendUrl + preview.path + "?nonce=<random>"), fed with the same postMessage protocol as the CMS
     * block preview (cms/js/block-editor/block-preview.js). Messages count only from that frame's window, at the
     * frontend origin, with the frame's nonce; the draft is posted only to the frontend origin. The frame is created
     * when its panel is first shown and is re-posted (debounced) after every change.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var DEVICES = [['desktop', 'Desktop', '100%'], ['tablet', 'Tablet', '768px'], ['mobile', 'Mobile', '375px']];
    var MAX_HEIGHT = 6000;
    var READY_FALLBACK_MS = 300;

    function host(app) {
        return document.getElementById(app.config.previewRootId || 'dynamic-form-builder-preview')
            || document.querySelector('[data-df-panel="preview"]');
    }

    function frameUrl(app, nonce) {
        var preview = app.config.preview || {};
        var configured = String(preview.frontendUrl || '').trim().replace(/\/+$/, '');
        // Only an http(s) frontend: anything else (blank, javascript:, data:) falls back to this site.
        var base = /^https?:\/\/[^/?#\\\s]+/i.test(configured) ? configured : window.location.origin;
        var path = typeof preview.path === 'string' && preview.path.charAt(0) === '/' ? preview.path : '/_block-preview';
        return base + path + '?nonce=' + encodeURIComponent(nonce);
    }

    function originOf(url) {
        try {
            return new URL(url, window.location.href).origin;
        } catch (e) {
            return window.location.origin;
        }
    }

    function payload(app) {
        return {type: 'cms-block-preview', nonce: app.preview.nonce, block: NS.definition.block(app), pageCssClass: ''};
    }

    function send(app) {
        var state = app.preview;
        if (!state || !state.ready || !state.iframe || !state.iframe.contentWindow) return;
        state.iframe.contentWindow.postMessage(payload(app), state.origin);
    }

    function setHeight(iframe, raw) {
        var height = Number(raw);
        if (!Number.isFinite(height) || height <= 20) return;
        iframe.style.height = Math.min(Math.ceil(height), MAX_HEIGHT) + 'px';
    }

    /** Create (or recreate) the frame with a fresh nonce. */
    function start(app) {
        var state = app.preview;
        var el = NS.util.el;
        state.started = true;
        state.ready = false;
        if (!NS.util.hasSecureRandom()) {
            state.frame.replaceChildren(el('p', {className: 'df-note df-note--warning',
                text: 'Preview unavailable: this browser has no secure random number generator.'}));
            return;
        }
        state.nonce = NS.util.randomHex(36);
        var src = frameUrl(app, state.nonce);
        state.origin = originOf(src);
        var iframe = el('iframe', {className: 'df-preview__iframe', title: 'Form preview', src: src, 'data-preview-nonce': state.nonce});
        iframe.addEventListener('load', function () {
            setTimeout(function () {
                if (state.iframe !== iframe || state.ready) return;
                state.ready = true;
                send(app);
            }, READY_FALLBACK_MS);
        });
        state.iframe = iframe;
        state.frame.replaceChildren(iframe);
    }

    function onMessage(app, event) {
        var state = app.preview;
        if (!state || !state.iframe || event.source !== state.iframe.contentWindow || event.origin !== state.origin) return;
        var data = event.data;
        if (!data || data.nonce !== state.nonce) return;
        if (data.type === 'cms-block-preview-ready') {
            state.ready = true;
            send(app);
        } else if (data.type === 'cms-block-preview-resize') {
            setHeight(state.iframe, data.height);
        }
    }

    function setDevice(app, device) {
        var state = app.preview;
        var entry = DEVICES.filter(function (candidate) { return candidate[0] === device; })[0];
        if (!entry) return;
        state.device = device;
        state.frame.style.width = entry[2];
        state.frame.setAttribute('data-df-device-active', device);
        Array.prototype.forEach.call(state.container.querySelectorAll('[data-df-device]'), function (button) {
            button.setAttribute('aria-pressed', button.getAttribute('data-df-device') === device ? 'true' : 'false');
        });
    }

    function render(app, target) {
        var el = NS.util.el;
        var buttons = DEVICES.map(function (device) {
            return el('button', {type: 'button', className: 'df-button df-button--small', 'data-df-device': device[0],
                'aria-pressed': 'false', text: device[1]});
        });
        var frame = el('div', {className: 'df-preview__frame', 'data-df-preview-frame': ''});
        var container = el('div', {className: 'df-preview', 'data-df-preview': ''}, [
            el('div', {className: 'df-preview__toolbar'}, [
                el('div', {className: 'df-preview__devices', role: 'group', 'aria-label': 'Preview width'}, buttons),
                el('button', {type: 'button', className: 'df-button df-button--small', 'data-df-preview-action': 'reload', text: 'Reload preview'}),
            ]),
            el('p', {className: 'df-field__hint', text: 'Shows the unsaved draft. Nothing is submitted, no codes are sent and no files are stored.'}),
            el('div', {className: 'df-preview__stage'}, [frame]),
        ]);
        target.appendChild(container);
        return {container: container, frame: frame};
    }

    function attach(app) {
        var target = host(app);
        if (!target) return;
        var parts = render(app, target);
        app.preview = {container: parts.container, frame: parts.frame, iframe: null, nonce: '', origin: '', ready: false,
            started: false, device: 'desktop', debounced: NS.util.debounce(function () { send(app); }, 300)};
        setDevice(app, 'desktop');
        app.cleanups.push(function () {
            app.preview.debounced.cancel();
            parts.container.remove();
        });
        app.listen(window, 'message', function (event) { onMessage(app, event); });
        app.listen(parts.container, 'click', function (event) {
            var button = event.target.closest ? event.target.closest('button') : null;
            if (!button) return;
            if (button.hasAttribute('data-df-device')) setDevice(app, button.getAttribute('data-df-device'));
            else if (button.getAttribute('data-df-preview-action') === 'reload') start(app);
        });
        app.listen(document, 'df:tabchange', function (event) {
            if (event.detail && event.detail.tab === 'preview' && !app.preview.started) start(app);
        });
        if (!target.closest('[hidden]')) start(app);
    }

    /** Re-post the draft shortly after a change (a no-op until the frame is ready). */
    function schedule(app) {
        if (app.preview && app.preview.started) app.preview.debounced();
    }

    NS.preview = {attach: attach, schedule: schedule, send: send, payload: payload, DEVICES: DEVICES};
})();
