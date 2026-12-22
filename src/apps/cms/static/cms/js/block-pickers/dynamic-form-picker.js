(function () {
    /**
     * Fields of a "Dynamic Form" (dynamic_form) block: which form it shows (by slug) and how it is presented.
     *
     * The forms come from window.CMS_BLOCK_EXTENSIONS.dynamic_form, built by the dynamic forms app:
     * {forms: [{slug, title, status, status_label, change_url, responses_url, preview_url}], add_url, options_url}.
     * Creating, editing and reviewing forms open in a new tab, so the page's unsaved blocks stay as they are;
     * "Refresh list" re-reads the forms from options_url and redraws only the form pickers. The file also registers the
     * block's preview-data loader (window.ITGCmsBlockPreviewData.dynamic_form) used by block-preview.js.
     */
    const P = window.ITGCmsBlockPrimitives;
    const WIDTHS = [['narrow', 'Narrow'], ['standard', 'Standard'], ['wide', 'Wide']];
    const DEFAULT_PREVIEW_URL = '/admin/dynamic_forms/dynamicform/preview-definition/';
    let refreshing = false;
    let refreshNote = '';

    function config() {
        const all = window.CMS_BLOCK_EXTENSIONS;
        const own = all && typeof all === 'object' ? all.dynamic_form : null;
        return own && typeof own === 'object' ? own : null;
    }

    function forms() {
        const own = config();
        return own && Array.isArray(own.forms) ? own.forms.filter(form => form && typeof form.slug === 'string') : [];
    }

    function normalizeSlug(value) {
        return typeof value === 'string' ? value.trim().toLowerCase() : '';
    }

    // Only site-relative admin URLs become links: never javascript:, data: or another host.
    function safePath(url) {
        return typeof url === 'string' && url.startsWith('/') && !url.startsWith('//') && !url.startsWith('/\\') ? url : '';
    }

    function link(label, url) {
        const href = safePath(url);
        if (!href) return '';
        return `<a class="i2g-admin-action" href="${P.escapeAttr(href)}" target="_blank" rel="noopener">${P.escapeHtml(label)}</a>`;
    }

    function formLabel(form) {
        const status = form.status_label ? ` — ${form.status_label}` : '';
        return `${form.title || form.slug} (${form.slug})${status}`;
    }

    function renderSelect(slug, idx) {
        const list = forms();
        const options = [['', '— select a form —']].concat(list.map(form => [form.slug, formLabel(form)]));
        // A stored slug that matches no form stays visible so the editor can see and fix it.
        if (slug && !list.some(form => form.slug === slug)) options.push([slug, `Unknown form (${slug}) — pick another`]);
        const id = `cms-dynamic-form-${idx}`;
        return `<div class="cms-block-field"><label for="${id}">Form</label>`
            + `<select id="${id}" aria-describedby="${id}-status" ${P.actionAttrs('selectDynamicForm', 'change', [idx], 'value')}>`
            + options.map(([value, label]) => `<option value="${P.escapeAttr(value)}"${value === slug ? ' selected' : ''}>${P.escapeHtml(label)}</option>`).join('')
            + '</select></div>';
    }

    function renderStatus(slug, form, idx) {
        const open = `<p id="cms-dynamic-form-${idx}-status" class="field-hint cms-dynamic-form-status">`;
        if (form) {
            const label = P.escapeHtml(form.status_label || form.status || 'Unknown');
            const note = form.status === 'open' ? '' : ' Visitors can respond only while the form is open.';
            return `${open}Status: <strong>${label}</strong>.${note}</p>`;
        }
        if (!slug) return `${open}Pick the form this block shows.</p>`;
        return `${open}No dynamic form has the slug "${P.escapeHtml(slug)}". `
            + 'Pick another form, or create it under CMS &gt; Dynamic Forms and refresh the list. The page cannot be saved until then.</p>';
    }

    function renderDetails(slug, idx) {
        const own = config() || {};
        const form = forms().find(item => item.slug === slug) || null;
        const links = [link('Create new form', own.add_url)];
        if (form) links.push(link('Edit selected form', form.change_url), form.responses_url ? link('View responses', form.responses_url) : '');
        return renderStatus(slug, form, idx)
            + `<div class="cms-dynamic-form-links" style="display:flex;flex-wrap:wrap;gap:8px;margin:8px 0;">${links.join('')}</div>`;
    }

    function renderRefresh() {
        const own = config() || {};
        if (!safePath(own.options_url)) return '';
        const label = refreshing ? 'Refreshing…' : 'Refresh list';
        return `<button type="button" class="i2g-admin-action cms-dynamic-form-refresh"${refreshing ? ' disabled' : ''} ${P.actionAttrs('refreshDynamicFormList', 'click', [])}>${label}</button>`
            + `<span class="field-hint cms-dynamic-form-refresh-note" role="status">${P.escapeHtml(refreshNote)}</span>`;
    }

    function renderPicker(slug, idx) {
        return renderSelect(slug, idx)
            + `<div class="cms-dynamic-form-picker-details">${renderDetails(slug, idx)}</div>`
            + `<div class="cms-block-field">${renderRefresh()}</div>`;
    }

    function renderOptions(data, idx) {
        const width = WIDTHS.some(([value]) => value === data.width) ? data.width : 'standard';
        return '<div class="cms-block-field-row">' + P.selectField('Width', width, idx, 'width', WIDTHS) + '</div>'
            + P.checkboxField('Show the form title', data.show_title !== false, idx, 'show_title')
            + P.checkboxField('Show the form description', data.show_description !== false, idx, 'show_description')
            + P.checkboxField('Show progress on multi-page forms', data.show_progress !== false, idx, 'show_progress');
    }

    function renderFields(data, idx) {
        const slug = normalizeSlug(data.form_slug);
        if (!config()) {
            const current = slug ? ` This block points at "${P.escapeHtml(slug)}".` : '';
            return `<div class="cms-block-field"><span class="field-hint">Dynamic forms are not available on this site.${current}</span></div>`;
        }
        return `<div class="cms-dynamic-form-picker" data-block-idx="${idx}" data-form-slug="${P.escapeAttr(slug)}">${renderPicker(slug, idx)}</div>`
            + renderOptions(data, idx)
            + '<div class="cms-block-field"><span class="field-hint">Forms are built under CMS &gt; Dynamic Forms. '
            + 'These links open in a new tab, so this page keeps its unsaved changes; after creating a form, use Refresh list. '
            + 'The page stores only the form reference and these options, never responses.</span></div>';
    }

    function pickerRoots() {
        return Array.from(document.querySelectorAll('.cms-dynamic-form-picker[data-block-idx]'));
    }

    function redrawPickers() {
        pickerRoots().forEach(root => {
            root.innerHTML = renderPicker(root.getAttribute('data-form-slug') || '', Number(root.getAttribute('data-block-idx')));
        });
    }

    // Changes only the block's form reference and redraws its status and links (the editor keeps every other edit).
    window.selectDynamicForm = function (idx, value) {
        const slug = normalizeSlug(value);
        if (typeof window.updateBlockData === 'function') window.updateBlockData(idx, 'form_slug', slug);
        const root = pickerRoots().find(item => Number(item.getAttribute('data-block-idx')) === Number(idx));
        if (!root) return;
        root.setAttribute('data-form-slug', slug);
        const details = root.querySelector('.cms-dynamic-form-picker-details');
        if (details) details.innerHTML = renderDetails(slug, Number(idx));
    };

    // Re-reads the forms (e.g. one just created in another tab) without re-rendering or reloading the page editor.
    window.refreshDynamicFormList = function () {
        const own = config();
        const url = own ? safePath(own.options_url) : '';
        if (!url || refreshing || typeof window.fetch !== 'function') return;
        refreshing = true;
        refreshNote = '';
        redrawPickers();
        window.fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
            .then(response => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .then(body => {
                if (!body || !Array.isArray(body.forms)) throw new Error('Unexpected form list');
                own.forms = body.forms;
                refreshNote = 'The form list is up to date.';
            })
            .catch(() => { refreshNote = 'The form list could not be refreshed. Try again.'; })
            .finally(() => {
                refreshing = false;
                redrawPickers();
            });
    };

    // The per-block preview (block-preview.js) shows the form's current draft: its definition, fetched with the admin
    // session, is posted to the preview frame as data.preview_definition (never stored). Any failure posts the block
    // unchanged. The form's own preview_url is used when the picker lists it.
    function loadPreviewData(data) {
        const slug = normalizeSlug(data.form_slug);
        if (!slug || typeof window.fetch !== 'function') return null;
        const form = forms().find(item => item.slug === slug);
        const url = (form && safePath(form.preview_url)) || `${DEFAULT_PREVIEW_URL}?slug=${encodeURIComponent(slug)}`;
        return window.fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
            .then(response => (response.ok ? response.json() : null))
            .then(definition => (definition && typeof definition === 'object' && !Array.isArray(definition)
                ? Object.assign({}, data, { preview_definition: definition })
                : data))
            .catch(() => data);
    }

    window.ITGCmsBlockPreviewData = Object.assign(window.ITGCmsBlockPreviewData || {}, { dynamic_form: loadPreviewData });
    window.ITGCmsDynamicFormPicker = { renderFields, loadPreviewData };
})();
