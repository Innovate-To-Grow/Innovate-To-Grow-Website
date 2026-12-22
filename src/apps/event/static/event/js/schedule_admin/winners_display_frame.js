/**
 * The Winners display page's preview frame: the site's own /_winners-preview, framed at FRONTEND_URL (the iframe's
 * data-preview-base) with a random nonce per frame, the way the footer editor frames /_footer-preview
 * (cms/static/layout/js/footer/preview.js). The frame renders the real winners section from what the page posts.
 *
 *   page -> frame: { type: 'schedule-winners-preview', nonce, seq, payload, context }
 *   frame -> page: { type: 'schedule-winners-preview-ready' | 'schedule-winners-preview-rendered' |
 *                    'schedule-winners-preview-resize', nonce, seq?, height? }
 *
 * A message counts only when it comes from the frame's own window and origin and carries its nonce, and the page posts
 * only to that origin. The frame announces itself to the admin origin it was built for; when that is not this page's
 * (local development, another admin host), the page posts anyway once the frame has loaded, as the block editor's
 * preview does, and repeats the latest message until the frame confirms a render. The device buttons set the frame's
 * width and scale it down to fit the panel.
 */
(function () {
    "use strict";

    var PREVIEW_PATH = "/_winners-preview";
    var DEVICE_WIDTHS = { desktop: 1170, tablet: 768, phone: 390 };
    var READY_TIMEOUT_MS = 8000; // a frame that has not answered by then is reported as unavailable
    var LOAD_FALLBACK_MS = 300; // after the frame's load event, the page posts without waiting for its announcement
    var RESEND_MS = 500; // until the frame confirms a render
    var MIN_HEIGHT = 160;
    var MAX_HEIGHT = 4000;

    function createNonce() {
        if (!window.crypto || typeof window.crypto.getRandomValues !== "function") return "";
        var bytes = new Uint8Array(18);
        window.crypto.getRandomValues(bytes);
        return Array.from(bytes, function (value) { return value.toString(16).padStart(2, "0"); }).join("");
    }

    // data-preview-base is page text, so it may only choose an http(s) host and path for the frame: the URL is rebuilt
    // from a fixed scheme, so a javascript:/data: base gives no URL at all and credentials are dropped.
    function previewUrl(baseText, nonce) {
        var base;
        try {
            base = new URL(baseText || window.location.origin, window.location.href);
        } catch (e) {
            return "";
        }
        if (base.protocol !== "https:" && base.protocol !== "http:") return "";
        var path = base.pathname.replace(/\/+$/, "") + PREVIEW_PATH + "?nonce=" + encodeURIComponent(nonce);
        return (base.protocol === "https:" ? "https://" : "http://") + base.host + path;
    }

    function isLocalHost(url) {
        return /^(localhost|127\.0\.0\.1|\[::1\])$/.test(new URL(url).hostname);
    }

    function unavailableText(src) {
        var text = "Preview unavailable: the site's preview page did not load (FRONTEND_URL " + new URL(src).origin + ").";
        return isLocalHost(src) ? text + " In local development, start the frontend with npm run dev." : text;
    }

    /**
     * Frames the preview in ``iframe`` inside ``stage``. ``handlers``: ready(), rendered(seq) and unavailable(text).
     * Returns { post(seq, payload), isReady(), setDevice(name) }, or null when no frame could be started.
     */
    function create(iframe, stage, handlers) {
        var nonce = createNonce();
        if (!nonce) {
            handlers.unavailable("Preview unavailable: this browser has no secure random number generator.");
            return null;
        }
        var src = previewUrl(iframe.getAttribute("data-preview-base"), nonce);
        if (!src) {
            handlers.unavailable("Preview unavailable: the frontend URL is not an http(s) URL.");
            return null;
        }
        var origin = new URL(src).origin;
        var ready = false; // the page may post: the frame announced itself, or it loaded (the fallback)
        var latest = null; // the last message posted, repeated until the frame answers
        var resendTimer = null;
        var height = 0;
        var device = "desktop";
        var readyTimer = window.setTimeout(function () {
            window.clearInterval(resendTimer);
            handlers.unavailable(unavailableText(src));
        }, READY_TIMEOUT_MS);

        function send() {
            if (latest && iframe.contentWindow) iframe.contentWindow.postMessage(latest, origin);
        }

        // The frame announced itself or confirmed a render: it is listening.
        function answered() {
            window.clearTimeout(readyTimer);
            window.clearInterval(resendTimer);
        }

        function start() {
            ready = true;
            handlers.ready();
        }

        function fit() {
            var width = DEVICE_WIDTHS[device];
            var scale = Math.min(1, (stage.clientWidth || width) / width);
            var shown = Math.max(height, MIN_HEIGHT);
            iframe.style.width = width + "px";
            iframe.style.height = shown + "px";
            iframe.style.transform = scale < 1 ? "scale(" + scale + ")" : "";
            stage.style.height = Math.ceil(shown * scale) + "px";
        }

        function onMessage(event) {
            if (event.source !== iframe.contentWindow || event.origin !== origin) return;
            var message = event.data;
            if (!message || typeof message !== "object" || message.nonce !== nonce) return;
            if (message.type === "schedule-winners-preview-ready") {
                answered();
                if (ready) send(); // already posting (the fallback), or the frame reloaded: it needs the latest again
                else start();
            } else if (message.type === "schedule-winners-preview-rendered") {
                answered();
                if (typeof message.seq === "number" && isFinite(message.seq)) handlers.rendered(message.seq);
            } else if (message.type === "schedule-winners-preview-resize") {
                var reported = Number(message.height);
                if (!isFinite(reported) || reported <= 0) return;
                height = Math.min(Math.ceil(reported), MAX_HEIGHT);
                fit();
            }
        }

        window.addEventListener("message", onMessage);
        iframe.addEventListener("load", function () {
            window.setTimeout(function () {
                if (ready) return;
                resendTimer = window.setInterval(send, RESEND_MS);
                start();
            }, LOAD_FALLBACK_MS);
        });
        // The panel's width changes with the window and with the admin's sidebar: refit the frame either way.
        if (typeof window.ResizeObserver === "function") new window.ResizeObserver(fit).observe(stage);
        else window.addEventListener("resize", fit);
        iframe.setAttribute("src", src);
        fit();

        return {
            isReady: function () { return ready; },
            post: function (seq, payload) {
                if (!ready || !iframe.contentWindow) return false;
                latest = { type: "schedule-winners-preview", nonce: nonce, seq: seq, payload: payload, context: {} };
                send();
                return true;
            },
            setDevice: function (name) {
                if (!DEVICE_WIDTHS[name]) return;
                device = name;
                fit();
            },
        };
    }

    window.I2GWinnersPreviewFrame = { create: create, previewUrl: previewUrl, DEVICE_WIDTHS: DEVICE_WIDTHS };
}());
