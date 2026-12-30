(function () {
    const BLOCK_SCHEMAS = window.CMS_BLOCK_SCHEMAS || {};
    const BLOCK_TYPE_CHOICES = window.CMS_BLOCK_TYPE_CHOICES || [];
    const PROTOTYPE_POLLUTION_KEYS = new Set(['__proto__', 'prototype', 'constructor']);

    function escapeHtml(val) {
        const div = document.createElement('div');
        div.textContent = val || '';
        return div.innerHTML;
    }

    function escapeAttr(val) {
        return String(val || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function getTypeLabel(type) {
        for (let i = 0; i < BLOCK_TYPE_CHOICES.length; i++) if (BLOCK_TYPE_CHOICES[i][0] === type) return BLOCK_TYPE_CHOICES[i][1];
        return type;
    }

    function getDefaultData(blockType) {
        const schema = BLOCK_SCHEMAS[blockType];
        if (!schema) return {};
        const data = {};
        schema.required.forEach(field => { data[field] = ['items', 'sections', 'columns', 'rows', 'proposals'].includes(field) ? [] : ''; });
        if (blockType === 'embed') {
            data.sandbox = window.CMS_EMBED_DEFAULT_SANDBOX || 'allow-scripts allow-same-origin allow-forms allow-popups';
            data.aspect_ratio = '16:9';
            data.allowfullscreen = true;
        }
        if (blockType === 'sponsor_wall' || blockType === 'sponsor_custom_wall') data.show_without_logo = true;
        if (blockType === 'sponsor_custom_wall') { data.heading = ''; data.years = []; data.sponsor_ids = []; }
        if (blockType === 'embed_widget') {
            data.aspect_ratio = '';
            data.hidden_sections = [];
        }
        if (blockType === 'dynamic_form') Object.assign(data, { show_title: true, show_description: true, width: 'standard', show_progress: true });
        return data;
    }

    function fieldId(prefix, blockIdx, dataPath) {
        return `${prefix}-${blockIdx}-${String(dataPath || '').replace(/[^A-Za-z0-9_-]+/g, '-')}`;
    }

    function actionAttrs(call, eventName, args, valueSource) {
        const serializedArgs = escapeAttr(JSON.stringify(args || []));
        const valueAttr = valueSource ? ` data-admin-value="${escapeAttr(valueSource)}"` : '';
        return `data-admin-call="${escapeAttr(call)}" data-admin-event="${escapeAttr(eventName)}" data-admin-args="${serializedArgs}"${valueAttr}`;
    }

    function assetButton(kind, blockIdx, dataPath, filter, fieldIdValue) {
        const label = kind === 'html' ? 'Insert Asset' : 'Select Asset';
        return `<button type="button" class="cms-asset-picker-trigger" data-asset-target-kind="${escapeAttr(kind)}" data-block-idx="${blockIdx}" data-data-path="${escapeAttr(dataPath)}" data-asset-filter="${escapeAttr(filter || 'any')}" data-field-id="${escapeAttr(fieldIdValue)}">${escapeHtml(label)}</button>`;
    }

    function textField(label, value, blockIdx, dataPath, options) {
        const opts = options || {};
        const id = fieldId('cms-field', blockIdx, dataPath);
        const picker = opts.asset ? assetButton('url', blockIdx, dataPath, opts.asset, id) : '';
        return `<div class="cms-block-field"><label for="${escapeAttr(id)}">${escapeHtml(label)}</label><div class="cms-asset-field-control"><input id="${escapeAttr(id)}" type="text" value="${escapeAttr(value)}" ${actionAttrs('updateBlockData', 'input', [blockIdx, dataPath], 'value')}>${picker}</div></div>`;
    }
    function textFieldDirect(label, value, blockIdx, dataPath) { return `<div class="cms-block-field"><label>${escapeHtml(label)}</label><input type="text" value="${escapeAttr(value)}" ${actionAttrs('updateBlockDataDirect', 'input', [blockIdx, dataPath], 'value')}></div>`; }
    function plainTextField(label, value, blockIdx, dataPath) {
        const id = fieldId('cms-text-field', blockIdx, dataPath);
        return `<div class="cms-block-field"><label for="${escapeAttr(id)}">${escapeHtml(label)}</label><textarea id="${escapeAttr(id)}" rows="4" ${actionAttrs('updateBlockData', 'input', [blockIdx, dataPath], 'value')}>${escapeHtml(value)}</textarea></div>`;
    }
    function htmlField(label, value, blockIdx, dataPath) {
        const id = fieldId('cms-html-field', blockIdx, dataPath);
        return `<div class="cms-block-field"><div class="cms-asset-html-label-row"><label for="${escapeAttr(id)}">${escapeHtml(label)}</label>${assetButton('html', blockIdx, dataPath, 'any', id)}</div><textarea id="${escapeAttr(id)}" class="html-field" ${actionAttrs('updateBlockData', 'input', [blockIdx, dataPath], 'value')}>${escapeHtml(value || '')}</textarea><span class="field-hint">Supports HTML markup</span></div>`;
    }
    function selectField(label, value, blockIdx, dataPath, options) { return `<div class="cms-block-field field-small"><label>${escapeHtml(label)}</label><select ${actionAttrs('updateBlockData', 'change', [blockIdx, dataPath], 'value')}>${options.map(opt => `<option value="${escapeAttr(opt[0])}"${String(value) === String(opt[0]) ? ' selected' : ''}>${escapeHtml(opt[1])}</option>`).join('')}</select></div>`; }
    function checkboxField(label, value, blockIdx, dataPath) { const id = 'cb-' + blockIdx + '-' + dataPath.replace(/\./g, '-'); return `<div class="cms-block-field-checkbox"><input type="checkbox" id="${id}"${value ? ' checked' : ''} ${actionAttrs('updateBlockData', 'change', [blockIdx, dataPath], 'checked')}><label for="${id}">${escapeHtml(label)}</label></div>`; }
    function renderJsonSubEditor(data, blockIdx, fieldName, label) { return `<div class="cms-json-subeditor"><div class="cms-block-field"><label>${escapeHtml(label || 'Data (JSON)')}</label><textarea ${actionAttrs('updateBlockDataJson', 'input', [blockIdx, fieldName || ''], 'value')}>${escapeHtml(JSON.stringify(fieldName ? data[fieldName] : data, null, 2))}</textarea></div></div>`; }

    function renderRepeater(label, items, blockIdx, fieldName, renderItem) {
        const itemsHtml = !items.length ? '<p style="color:#999; font-style:italic; font-size:13px;">No items yet.</p>' : items.map((item, itemIdx) => {
            let itemActions = '';
            if (itemIdx > 0) itemActions += `<button type="button" ${actionAttrs('moveRepeaterItem', 'click', [blockIdx, fieldName, itemIdx, -1])}>&uarr;</button>`;
            if (itemIdx < items.length - 1) itemActions += `<button type="button" ${actionAttrs('moveRepeaterItem', 'click', [blockIdx, fieldName, itemIdx, 1])}>&darr;</button>`;
            itemActions += `<button type="button" class="btn-repeater-delete" ${actionAttrs('removeRepeaterItem', 'click', [blockIdx, fieldName, itemIdx])}>&times;</button>`;
            return `<div class="cms-repeater-item"><div class="cms-repeater-item-header"><span class="cms-repeater-item-number">Item ${itemIdx + 1}</span><div class="cms-repeater-item-actions">${itemActions}</div></div>${renderItem(item, itemIdx)}</div>`;
        }).join('');
        return `<div class="cms-repeater"><div class="cms-repeater-header"><label>${escapeHtml(label)}</label></div><div class="cms-repeater-items">${itemsHtml}</div><button type="button" class="btn-repeater-add" ${actionAttrs('addRepeaterItem', 'click', [blockIdx, fieldName])}>+ Add ${escapeHtml(label.replace(/s$/, ''))}</button></div>`;
    }

    function isSafePathPart(part) {
        return part !== '' && !PROTOTYPE_POLLUTION_KEYS.has(part);
    }

    function pathKey(part) {
        return /^\d+$/.test(part) ? parseInt(part, 10) : part;
    }

    function setNestedValue(obj, path, value) {
        if (!obj || typeof obj !== 'object' || typeof path !== 'string') return;
        const parts = path.split('.');
        if (!parts.length || !parts.every(isSafePathPart)) return;
        let current = obj;
        for (let i = 0; i < parts.length - 1; i++) {
            const key = pathKey(parts[i]);
            if (
                !Object.prototype.hasOwnProperty.call(current, key) ||
                current[key] === null ||
                typeof current[key] !== 'object'
            ) {
                current[key] = {};
            }
            current = current[key];
        }
        const lastKey = pathKey(parts[parts.length - 1]);
        current[lastKey] = value;
    }

    function getRepeaterDefault(blockType, fieldName) {
        const defaults = {
            'faq_list.items': () => ({question: '', answer_html: ''}),
            'link_list.items': () => ({label: '', url: '', description: '', is_external: false}),
            'cta_group.items': () => ({label: '', href: '', style: ''}),
            'contact_info.items': () => ({label: '', value: '', type: 'email'}),
            'section_group.sections': () => ({heading: '', heading_level: '', body_html: ''}),
            'table.columns': () => '',
            'numbered_list.items': () => '',
            'proposal_cards.proposals': () => ({type: '', title: '', organization: '', background: '', problem: '', objectives: ''}),
            'navigation_grid.items': () => ({title: '', url: '', description: '', is_external: false}),
        };
        return defaults[blockType + '.' + fieldName] ? defaults[blockType + '.' + fieldName]() : {};
    }

    window.ITGCmsBlockPrimitives = { escapeHtml, escapeAttr, actionAttrs, getTypeLabel, getDefaultData, textField, textFieldDirect, plainTextField, htmlField, selectField, checkboxField, renderJsonSubEditor, renderRepeater, setNestedValue, getRepeaterDefault };
})();
