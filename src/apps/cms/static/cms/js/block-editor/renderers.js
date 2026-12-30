(function () {
    const P = window.ITGCmsBlockPrimitives;

    function renderAll(blocks, collapsedSet, previewSet) {
        const container = document.getElementById('cms-blocks-container');
        if (!container) return;
        container.innerHTML = !blocks.length ? '<p class="cms-blocks-empty">No content blocks yet. Add blocks using the dropdown below.</p>' : blocks.map((block, idx) => renderBlockCard(block, idx, blocks, collapsedSet, previewSet)).join('');
        const jsonEditor = document.getElementById('json-editor');
        if (jsonEditor) jsonEditor.value = JSON.stringify(blocks, null, 2);
        initHtmlCodeEditors(container);
        if (window.ITGCmsBlockPreview && previewSet && previewSet.size) {
            window.ITGCmsBlockPreview.initIframes(blocks);
        }
    }

    function initHtmlCodeEditors(container) {
        if (!window.CodeMirror || typeof window.CodeMirror.fromTextArea !== 'function') {
            container.querySelectorAll('textarea.html-field').forEach(textarea => { textarea.style.minHeight = '360px'; });
            return;
        }
        container.querySelectorAll('textarea.html-field').forEach(textarea => {
            if (textarea._cmInstance) return;
            const cm = window.CodeMirror.fromTextArea(textarea, { mode: 'htmlmixed', lineNumbers: true, lineWrapping: true, tabSize: 2, indentUnit: 2, viewportMargin: Infinity });
            textarea._cmInstance = cm;
            cm.setSize(null, 380);
            cm.on('change', instance => {
                const target = instance.getTextArea();
                target.value = instance.getValue();
                try { target.dispatchEvent(new Event('input', { bubbles: true })); }
                catch (e) { const evt = document.createEvent('Event'); evt.initEvent('input', true, true); target.dispatchEvent(evt); }
            });
        });
    }

    function renderBlockCard(block, idx, blocks, collapsedSet, previewSet) {
        const isCollapsed = collapsedSet.has(idx);
        const isPreview = previewSet && previewSet.has(idx);
        let actions = '';
        actions += `<button type="button" class="btn-block-preview-toggle${isPreview ? ' is-active' : ''}" ${P.actionAttrs('toggleBlockPreview', 'click', [idx])} title="Toggle preview"><span class="material-symbols-outlined">visibility</span></button>`;
        if (idx > 0) actions += `<button type="button" class="btn-block-move" ${P.actionAttrs('moveBlock', 'click', [idx, -1])} title="Move up">&uarr;</button>`;
        if (idx < blocks.length - 1) actions += `<button type="button" class="btn-block-move" ${P.actionAttrs('moveBlock', 'click', [idx, 1])} title="Move down">&darr;</button>`;
        actions += `<button type="button" class="btn-block-delete" ${P.actionAttrs('removeBlock', 'click', [idx])} title="Delete block">&times;</button>`;
        let previewPane = '';
        if (isPreview && window.ITGCmsBlockPreview) {
            previewPane = window.ITGCmsBlockPreview.renderPreviewPane(block, idx);
        }
        return `<div class="cms-block-card${isCollapsed ? ' is-collapsed' : ''}" data-index="${idx}"><div class="cms-block-card-header" ${P.actionAttrs('toggleCollapse', 'click', [idx])}><span class="cms-block-card-title"><span class="cms-block-collapse-icon">&rsaquo;</span><span class="block-order">#${idx + 1}</span><span class="cms-block-type-badge type-${P.escapeAttr(block.block_type)}">${P.escapeHtml(P.getTypeLabel(block.block_type))}</span><span class="cms-block-label-text">${P.escapeHtml(block.admin_label || '')}</span></span><div class="cms-block-card-actions">${actions}</div></div>${isCollapsed ? '' : `<div class="cms-block-card-body">${renderAdminLabel(block, idx)}${renderBlockFields(block, idx)}${previewPane}</div>`}</div>`;
    }

    function renderAdminLabel(block, idx) { return `<div class="cms-block-admin-label"><label>Admin Label</label><input type="text" value="${P.escapeAttr(block.admin_label)}" placeholder="Optional label for admin identification" ${P.actionAttrs('updateBlockProp', 'change', [idx, 'admin_label'], 'value')}></div>`; }
    function renderBlockFields(block, idx) { const renderer = renderers[block.block_type]; return renderer ? renderer(block.data || {}, idx) : P.renderJsonSubEditor(block.data || {}, idx); }
    function renderHeroFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.textField('Subheading', data.subheading, idx, 'subheading') + '<div class="cms-block-field-row">' + P.textField('Image URL', data.image_url, idx, 'image_url', {asset: 'image'}) + P.textField('Image Alt Text', data.image_alt, idx, 'image_alt') + '</div>'; }
    function renderRichTextField(data, idx) { return '<div class="cms-block-field-row">' + P.textField('Heading', data.heading, idx, 'heading') + P.selectField('Heading Level', data.heading_level, idx, 'heading_level', [['', 'Default'], ['1', 'H1'], ['2', 'H2'], ['3', 'H3'], ['4', 'H4'], ['5', 'H5'], ['6', 'H6']]) + '</div>' + P.htmlField('Body HTML', data.body_html, idx, 'body_html'); }
    function renderFaqListFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.renderRepeater('FAQ Items', data.items || [], idx, 'items', (item, itemIdx) => P.textField('Question', item.question, idx, 'items.' + itemIdx + '.question') + P.htmlField('Answer HTML', item.answer_html, idx, 'items.' + itemIdx + '.answer_html')); }
    function renderLinkListFields(data, idx) { return '<div class="cms-block-field-row">' + P.textField('Heading', data.heading, idx, 'heading') + P.selectField('Style', data.style, idx, 'style', [['list', 'List'], ['grid', 'Grid'], ['inline', 'Inline']]) + '</div>' + P.renderRepeater('Links', data.items || [], idx, 'items', (item, itemIdx) => '<div class="cms-block-field-row">' + P.textField('Label', item.label, idx, 'items.' + itemIdx + '.label') + P.textField('URL', item.url, idx, 'items.' + itemIdx + '.url', {asset: 'any'}) + '</div><div class="cms-block-field-row">' + P.textField('Description', item.description, idx, 'items.' + itemIdx + '.description') + '</div>' + P.checkboxField('External link', item.is_external, idx, 'items.' + itemIdx + '.is_external')); }
    function renderCtaGroupFields(data, idx) { return P.renderRepeater('CTA Buttons', data.items || [], idx, 'items', (item, itemIdx) => '<div class="cms-block-field-row">' + P.textField('Label', item.label, idx, 'items.' + itemIdx + '.label') + P.textField('URL', item.href || item.url, idx, 'items.' + itemIdx + '.href', {asset: 'any'}) + P.textField('Style', item.style, idx, 'items.' + itemIdx + '.style') + '</div>'); }
    function renderImageTextFields(data, idx) { return '<div class="cms-block-field-row">' + P.textField('Heading', data.heading, idx, 'heading') + P.selectField('Image Position', data.image_position || 'right', idx, 'image_position', [['top', 'Top'], ['left', 'Left'], ['right', 'Right']]) + '</div><div class="cms-block-field-row">' + P.textField('Image URL', data.image_url, idx, 'image_url', {asset: 'image'}) + P.textField('Image Alt', data.image_alt, idx, 'image_alt') + '</div>' + P.htmlField('Body HTML', data.body_html, idx, 'body_html'); }
    function renderNoticeFields(data, idx) { return '<div class="cms-block-field-row">' + P.textField('Heading', data.heading, idx, 'heading') + P.selectField('Style', data.style, idx, 'style', [['info', 'Info'], ['warning', 'Warning'], ['success', 'Success']]) + '</div>' + P.htmlField('Body HTML', data.body_html, idx, 'body_html'); }
    function renderContactInfoFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.textField('Introduction (optional)', data.intro, idx, 'intro') + P.renderRepeater('Contacts', data.items || [], idx, 'items', (item, itemIdx) => '<div class="cms-block-field-row">' + P.textField('Label', item.label, idx, 'items.' + itemIdx + '.label') + P.textField('Value', item.value, idx, 'items.' + itemIdx + '.value') + P.selectField('Type', item.type === 'link' ? 'url' : item.type, idx, 'items.' + itemIdx + '.type', [['email', 'Email'], ['phone', 'Phone'], ['url', 'URL'], ['text', 'Text']]) + '</div>'); }
    function renderSectionGroupFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.renderRepeater('Sections', data.sections || [], idx, 'sections', (section, sectionIdx) => '<div class="cms-block-field-row">' + P.textField('Section Heading', section.heading, idx, 'sections.' + sectionIdx + '.heading') + P.selectField('Heading Level', section.heading_level, idx, 'sections.' + sectionIdx + '.heading_level', [['', 'Default'], ['2', 'H2'], ['3', 'H3'], ['4', 'H4'], ['5', 'H5']]) + '</div>' + P.htmlField('Body HTML', section.body_html, idx, 'sections.' + sectionIdx + '.body_html')); }
    function renderTableFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.renderRepeater('Columns', data.columns || [], idx, 'columns', (col, colIdx) => P.textFieldDirect('Column Name', col, idx, 'columns.' + colIdx)) + P.renderJsonSubEditor({ rows: data.rows || [] }, idx, 'rows', 'Rows (JSON)'); }
    function renderNumberedListFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.htmlField('Preamble HTML', data.preamble_html, idx, 'preamble_html') + P.renderRepeater('Items', data.items || [], idx, 'items', (item, itemIdx) => P.textFieldDirect('Item Text', item, idx, 'items.' + itemIdx)); }
    function renderProposalCardsFields(data, idx) {
        return P.textField('Heading', data.heading, idx, 'heading')
            + '<div class="cms-block-field-row">'
            + P.textField('Background label', data.background_label ?? 'Background', idx, 'background_label')
            + P.textField('Problem label', data.problem_label ?? 'Problem', idx, 'problem_label')
            + P.textField('Objectives label', data.objectives_label ?? 'Objectives', idx, 'objectives_label')
            + '</div><div class="cms-block-field-row">'
            + P.textField('Expand label', data.expand_label ?? 'Read', idx, 'expand_label')
            + P.textField('Collapse label', data.collapse_label ?? 'Hide', idx, 'collapse_label')
            + '</div>'
            + P.checkboxField('Expand the first proposal initially', data.open_first !== false, idx, 'open_first')
            + P.htmlField('Footer HTML', data.footer_html, idx, 'footer_html')
            + P.renderRepeater('Proposals', data.proposals || [], idx, 'proposals', (proposal, i) => {
                const path = 'proposals.' + i + '.';
                return '<div class="cms-block-field-row">'
                    + P.textField('Type', proposal.type, idx, path + 'type')
                    + P.textField('Title', proposal.title, idx, path + 'title')
                    + P.textField('Organization', proposal.organization, idx, path + 'organization')
                    + '</div>'
                    + P.plainTextField('Background', proposal.background, idx, path + 'background')
                    + P.plainTextField('Problem', proposal.problem, idx, path + 'problem')
                    + P.plainTextField('Objectives', proposal.objectives, idx, path + 'objectives');
            });
    }
    function renderNavigationGridFields(data, idx) { return P.textField('Heading', data.heading, idx, 'heading') + P.renderRepeater('Grid Items', data.items || [], idx, 'items', (item, itemIdx) => '<div class="cms-block-field-row">' + P.textField('Title', item.title, idx, 'items.' + itemIdx + '.title') + P.textField('URL', item.url, idx, 'items.' + itemIdx + '.url', {asset: 'any'}) + '</div>' + P.textField('Description', item.description, idx, 'items.' + itemIdx + '.description') + P.checkboxField('External link', item.is_external, idx, 'items.' + itemIdx + '.is_external')); }
    function renderEmbedFields(data, idx) {
        const allowedHosts = Array.isArray(window.CMS_EMBED_ALLOWED_HOSTS) ? window.CMS_EMBED_ALLOWED_HOSTS : [];
        const hostsHint = allowedHosts.length
            ? 'Allowed hosts: ' + allowedHosts.map(P.escapeHtml).join(', ')
            : 'No hosts allowlisted yet. Add some under CMS > Embed Allowed Hosts.';
        return P.textField('Heading (optional)', data.heading, idx, 'heading')
            + P.textField('Embed URL (https)', data.src, idx, 'src')
            + `<div class="cms-block-field"><span class="field-hint">${hostsHint}</span></div>`
            + P.textField('Accessible Title', data.title, idx, 'title')
            + '<div class="cms-block-field-row">'
            + P.selectField('Aspect Ratio', data.aspect_ratio, idx, 'aspect_ratio', [
                ['16:9', '16:9 (default)'],
                ['4:3', '4:3'],
                ['1:1', '1:1'],
                ['21:9', '21:9'],
                ['', 'Custom / fixed height'],
            ])
            + P.textField('Fixed Height (px, optional)', data.height, idx, 'height')
            + '</div>'
            + P.textField('Sandbox', data.sandbox, idx, 'sandbox')
            + '<div class="cms-block-field"><span class="field-hint">Space-separated sandbox tokens. Defaults applied if blank.</span></div>'
            + P.textField('Allow (permissions)', data.allow, idx, 'allow')
            + P.checkboxField('Allow fullscreen', data.allowfullscreen, idx, 'allowfullscreen');
    }

    // Like P.selectField, but wired to a dedicated editor action (the block
    // needs re-normalizing when the widget or its schedule changes).
    function renderEmbedWidgetSelectField(label, value, idx, options, action) {
        const call = action || 'updateEmbedWidgetSlug';
        const id = `cms-embed-${idx}-${call.replace(/[^A-Za-z0-9_-]+/g, '-')}`;
        return `<div class="cms-block-field field-small"><label for="${P.escapeAttr(id)}">${P.escapeHtml(label)}</label><select id="${P.escapeAttr(id)}" ${P.actionAttrs(call, 'change', [idx], 'value')}>${options.map(opt => `<option value="${P.escapeAttr(opt[0])}"${String(value || '') === String(opt[0]) ? ' selected' : ''}>${P.escapeHtml(opt[1])}</option>`).join('')}</select></div>`;
    }

    function renderHiddenSectionFields(data, idx) {
        const presets = window.getEmbedWidgetHiddenSectionPresets ? window.getEmbedWidgetHiddenSectionPresets(data.slug) : [];
        const selected = new Set(window.getEmbedWidgetSelectedHiddenSections ? window.getEmbedWidgetSelectedHiddenSections(data) : []);
        if (!presets.length) return '';
        const checkboxes = presets.map(preset => {
            const id = `hidden-section-${idx}-${P.escapeAttr(preset.key)}`;
            return '<div class="cms-block-field-checkbox">'
                + `<input type="checkbox" id="${id}"${selected.has(preset.key) ? ' checked' : ''} ${P.actionAttrs('updateEmbedWidgetHiddenSection', 'change', [idx, preset.key], 'checked')}>`
                + `<label for="${id}">${P.escapeHtml(preset.label)}</label>`
                + '</div>';
        }).join('');
        return '<div class="cms-block-hidden-sections">'
            + '<span class="cms-block-hidden-sections-title">Sections to hide</span>'
            + `<div class="cms-block-hidden-sections-options">${checkboxes}</div>`
            + '<span class="field-hint">Safe presets only. Options are filtered by the selected widget route.</span>'
            + '</div>';
    }

    function renderEmbedWidgetScheduleField(data, idx) {
        // Only widgets whose app route is schedule-selectable (see
        // app_routes.py) can pin a schedule, e.g. a specific event year. The
        // widget's own schedule is the default; the active schedule is the
        // final fallback when neither is set.
        const widget = window.findEmbedWidget ? window.findEmbedWidget(data.slug) : null;
        if (!widget || !widget.supports_schedule) return '';
        const schedules = Array.isArray(window.CMS_SCHEDULES) ? window.CMS_SCHEDULES : [];
        const widgetDefault = schedules.find(s => String(s.id) === String(widget.schedule_id || ''));
        const defaultLabel = widgetDefault
            ? `Widget default (${widgetDefault.name})`
            : 'Widget default (follows the active schedule)';
        const options = [['', defaultLabel]].concat(
            schedules.map(s => [s.id, s.is_active ? `${s.name} (currently active)` : s.name])
        );
        // A stored id that no longer matches any schedule must stay visible so the
        // editor can fix it; the backend rejects it on save otherwise.
        const current = String(data.schedule_id || '');
        if (current && !schedules.some(s => String(s.id) === current)) {
            options.push([current, `Unknown schedule (${current}) — pick another`]);
        }
        const hint = schedules.length
            ? 'Pick which event schedule (year) this block shows. Manage schedules under Events > Current Project and Schedule.'
            : 'No schedules defined yet. Add one under Events > Current Project and Schedule.';
        return renderEmbedWidgetSelectField('Schedule', current, idx, options, 'updateEmbedWidgetSchedule')
            + `<div class="cms-block-field"><span class="field-hint">${P.escapeHtml(hint)}</span></div>`;
    }

    function renderEmbedWidgetFields(data, idx) {
        const widgets = Array.isArray(window.CMS_EMBED_WIDGETS) ? window.CMS_EMBED_WIDGETS : [];
        const options = [['', '— select a widget —']].concat(
            widgets.map(w => [w.slug, w.label])
        );
        const emptyHint = widgets.length
            ? ''
            : '<div class="cms-block-field"><span class="field-hint">No embed widgets defined yet. Create one under CMS > CMS Embed Widgets.</span></div>';
        return P.textField('Heading (optional)', data.heading, idx, 'heading')
            + renderEmbedWidgetSelectField('Widget', data.slug, idx, options)
            + emptyHint
            + renderEmbedWidgetScheduleField(data, idx)
            + '<div class="cms-block-field-row">'
            + P.selectField('Aspect Ratio', data.aspect_ratio, idx, 'aspect_ratio', [
                ['', 'Auto (resize to content)'],
                ['16:9', '16:9'],
                ['4:3', '4:3'],
                ['1:1', '1:1'],
                ['21:9', '21:9'],
            ])
            + P.textField('Fixed Height (px, optional)', data.height, idx, 'height')
            + '</div>'
            + renderHiddenSectionFields(data, idx);
    }

    function renderSponsorWallFields(data, idx) {
        return P.textField('Heading (optional)', data.heading, idx, 'heading')
            + P.textField('Year heading (use {year} for the year)', data.year_heading ?? '{year} Sponsors', idx, 'year_heading')
            + P.checkboxField('Show sponsors that have no logo yet (as their first letter)', data.show_without_logo !== false, idx, 'show_without_logo')
            + '<div class="cms-block-field"><span class="field-hint">Shows every year of the sponsor wall, newest first. Edit the sponsors, their logos and years under CMS &gt; Sponsors. To show only some years or sponsors, use a Customized Sponsor Wall block.</span></div>';
    }

    const renderers = { hero: renderHeroFields, rich_text: renderRichTextField, faq_list: renderFaqListFields, link_list: renderLinkListFields, cta_group: renderCtaGroupFields, image_text: renderImageTextFields, notice: renderNoticeFields, contact_info: renderContactInfoFields, section_group: renderSectionGroupFields, table: renderTableFields, numbered_list: renderNumberedListFields, proposal_cards: renderProposalCardsFields, navigation_grid: renderNavigationGridFields, sponsor_wall: renderSponsorWallFields, sponsor_custom_wall: (data, idx) => window.ITGCmsSponsorPicker.renderFields(data, idx), embed: renderEmbedFields, embed_widget: renderEmbedWidgetFields, dynamic_form: (data, idx) => window.ITGCmsDynamicFormPicker.renderFields(data, idx) };
    window.ITGCmsBlockRenderers = { renderAll: renderAll };
})();
