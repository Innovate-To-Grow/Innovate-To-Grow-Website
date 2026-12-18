(function () {
    /**
     * Per-block preview via iframe + postMessage.
     *
     * Each block preview loads the React frontend at /_block-preview inside an
     * iframe, then sends block data via postMessage.  The frontend renders it
     * with the real BlockRenderer — pixel-perfect with the public site.
     */

    var PREVIEW_PATH = '/_block-preview';
    // Map of blockIdx → iframe element for active previews
    var iframeReadyMap = {};

    function createPreviewNonce() {
        if (!window.crypto || typeof window.crypto.getRandomValues !== 'function') {
            return '';
        }
        var bytes = new Uint8Array(18);
        window.crypto.getRandomValues(bytes);
        return Array.from(bytes, function (value) {
            return value.toString(16).padStart(2, '0');
        }).join('');
    }

    function getPreviewUrl(nonce) {
        var config = window.CMS_ROUTE_EDITOR || {};
        var base = (config.frontendUrl || '').replace(/\/+$/, '') || window.location.origin;
        return base + PREVIEW_PATH + '?nonce=' + encodeURIComponent(nonce);
    }

    function getIframeOrigin(iframe) {
        try {
            return new URL(iframe.getAttribute('src') || iframe.src || '', window.location.href).origin;
        } catch (e) {
            return window.location.origin;
        }
    }

    function postToIframe(iframe, payload) {
        if (!iframe || !iframe.contentWindow) return;
        iframe.contentWindow.postMessage(payload, getIframeOrigin(iframe));
    }

    /**
     * Block types whose preview needs data that is never stored (a dynamic_form block's draft form definition)
     * register a loader in window.ITGCmsBlockPreviewData: loader(data) -> Promise of the data to post, or null.
     */
    function loadPreviewData(block) {
        var loaders = window.ITGCmsBlockPreviewData || {};
        var loader = Object.prototype.hasOwnProperty.call(loaders, block.block_type) ? loaders[block.block_type] : null;
        if (typeof loader !== 'function') return null;
        try { return loader(block.data || {}); } catch (e) { return null; }
    }

    // Posts one block; types with preview-only data wait for it, and only the newest post per frame is sent.
    function sendBlock(iframe, nonce, idx, block) {
        var pageCssClassEl = document.getElementById('id_page_css_class');
        var pageCssClass = pageCssClassEl ? pageCssClassEl.value : '';
        var seq = iframe._previewSeq = (iframe._previewSeq || 0) + 1;
        var post = function (data) {
            if (seq !== iframe._previewSeq) return;
            postToIframe(iframe, {
                type: 'cms-block-preview',
                nonce: nonce,
                block: { block_type: block.block_type, sort_order: idx, data: data },
                pageCssClass: pageCssClass,
            });
        };
        var pending = loadPreviewData(block);
        if (pending && typeof pending.then === 'function') pending.then(post, function () { post(block.data); });
        else post(block.data);
    }

    /**
     * Build the preview pane HTML with an iframe for a given block.
     * Called by renderers.js during renderAll().
     */
    function renderPreviewPane(block, idx) {
        var iframeId = 'cms-bp-iframe-' + idx;
        var nonce = createPreviewNonce();
        if (!nonce) {
            return '<div class="cms-block-preview-pane">'
                + '<div class="bp-label">Preview unavailable</div>'
                + '<div class="cms-block-preview-pane-inner">'
                + '<p>Secure random number generation is unavailable in this browser.</p>'
                + '</div></div>';
        }
        return '<div class="cms-block-preview-pane">'
            + '<div class="bp-label">Preview</div>'
            + '<div class="cms-block-preview-pane-inner">'
            + '<iframe id="' + iframeId + '" class="cms-bp-iframe" src="' + getPreviewUrl(nonce)
            + '" data-block-idx="' + idx + '" data-preview-nonce="' + nonce + '"></iframe>'
            + '</div></div>';
    }

    /**
     * Initialise iframes after renderAll() rebuilds the DOM.
     * Attaches load listeners and sends initial block data once the iframe is ready.
     */
    function initIframes(blocks) {
        iframeReadyMap = {};
        document.querySelectorAll('.cms-bp-iframe').forEach(function (iframe) {
            var idx = parseInt(iframe.getAttribute('data-block-idx'), 10);
            var nonce = iframe.getAttribute('data-preview-nonce') || '';
            if (isNaN(idx) || idx >= blocks.length) return;
            if (!nonce) return;

            function sendData() { sendBlock(iframe, nonce, idx, blocks[idx]); }

            // Listen for the "ready" signal from the iframe
            function onMessage(event) {
                if (event.source !== iframe.contentWindow) return;
                if (event.origin !== getIframeOrigin(iframe)) return;
                if (!event.data || event.data.nonce !== nonce) return;
                if (event.data && event.data.type === 'cms-block-preview-ready') {
                    iframeReadyMap[idx] = iframe;
                    sendData();
                    // Auto-resize once content renders
                    scheduleResize(iframe);
                } else if (event.data && event.data.type === 'cms-block-preview-resize') {
                    setIframeHeight(iframe, event.data.height);
                }
            }
            window.addEventListener('message', onMessage);
            iframe._previewCleanup = function () { window.removeEventListener('message', onMessage); };

            // If iframe is already loaded (cached), the ready message may have already fired
            // Give a fallback timeout to send data
            iframe.addEventListener('load', function () {
                setTimeout(function () {
                    if (!iframeReadyMap[idx]) {
                        iframeReadyMap[idx] = iframe;
                        sendData();
                        scheduleResize(iframe);
                    }
                }, 300);
            });
        });
    }

    /**
     * Send updated block data to a single preview iframe (real-time update).
     */
    function updatePreview(idx, block) {
        var iframe = iframeReadyMap[idx];
        if (!iframe || !iframe.contentWindow) return;
        var nonce = iframe.getAttribute('data-preview-nonce') || '';
        if (!nonce) return;
        sendBlock(iframe, nonce, idx, block);
        scheduleResize(iframe);
    }

    /**
     * Update all active preview iframes with current block data.
     */
    function refreshAllPreviews(blocks, previewSet) {
        previewSet.forEach(function (idx) {
            if (idx >= blocks.length) return;
            updatePreview(idx, blocks[idx]);
        });
    }

    /**
     * Auto-resize iframe to fit its content (no scrollbar in the iframe itself).
     */
    function scheduleResize(iframe) {
        setTimeout(function () { resizeIframe(iframe); }, 200);
        setTimeout(function () { resizeIframe(iframe); }, 600);
        setTimeout(function () { resizeIframe(iframe); }, 1500);
    }

    function resizeIframe(iframe) {
        try {
            var body = iframe.contentDocument && iframe.contentDocument.body;
            if (!body) return;
            setIframeHeight(iframe, body.scrollHeight + 16);
        } catch (e) {
            // Cross-origin previews resize through cms-block-preview-resize messages.
        }
    }

    function setIframeHeight(iframe, rawHeight) {
        var height = Number(rawHeight);
        if (!Number.isFinite(height) || height <= 20) return;
        iframe.style.height = Math.min(Math.ceil(height), 720) + 'px';
    }

    window.ITGCmsBlockPreview = {
        renderPreviewPane: renderPreviewPane,
        initIframes: initIframes,
        updatePreview: updatePreview,
        refreshAllPreviews: refreshAllPreviews,
    };
})();
