(function () {
    /**
     * Fields of a "Customized Sponsor Wall" (sponsor_custom_wall) block: a title, whole years of the sponsor wall,
     * and single sponsors. Both lists come from window.CMS_SPONSOR_WALL, the wall as the site shows it
     * ({years: [{year, sponsors: [{id, name, logo_url, website}]}]}), so only visible sponsors can be picked.
     */
    const P = window.ITGCmsBlockPrimitives;
    // Search text per block index; cleared when blocks move, are removed or replaced, so it never lands on another block.
    let filters = {};

    function wallYears() {
        const wall = window.CMS_SPONSOR_WALL;
        return wall && Array.isArray(wall.years) ? wall.years : [];
    }

    /** Every sponsor once, A-Z, with the years it is listed under. */
    function sponsorIndex() {
        const byId = new Map();
        wallYears().forEach(group => {
            (Array.isArray(group.sponsors) ? group.sponsors : []).forEach(sponsor => {
                if (!sponsor || !sponsor.id) return;
                if (!byId.has(sponsor.id)) byId.set(sponsor.id, { ...sponsor, years: [] });
                byId.get(sponsor.id).years.push(group.year);
            });
        });
        return Array.from(byId.values()).sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
    }

    function matches(sponsor, query) {
        return !query || sponsor.name.toLowerCase().includes(query.toLowerCase());
    }

    function renderYears(data, idx) {
        const picked = new Set(Array.isArray(data.years) ? data.years : []);
        const years = wallYears();
        if (!years.length) return '<p class="cms-sponsor-picker-empty">The sponsor wall is empty. Add sponsors under CMS &gt; Sponsors.</p>';
        return '<div class="cms-sponsor-picker-years">' + years.map(group => {
            const id = `cms-sponsor-year-${idx}-${group.year}`;
            const count = Array.isArray(group.sponsors) ? group.sponsors.length : 0;
            return '<div class="cms-block-field-checkbox">'
                + `<input type="checkbox" id="${id}"${picked.has(group.year) ? ' checked' : ''} ${P.actionAttrs('toggleBlockListValue', 'change', [idx, 'years', group.year, true], 'checked')}>`
                + `<label for="${id}">${P.escapeHtml(String(group.year))} <span class="cms-sponsor-picker-count">(${count})</span></label>`
                + '</div>';
        }).join('') + '</div>';
    }

    function renderSponsorRow(sponsor, idx, pickedIds, pickedYears) {
        const id = `cms-sponsor-pick-${idx}-${sponsor.id}`;
        const viaYear = sponsor.years.filter(year => pickedYears.has(year));
        const checked = viaYear.length > 0 || pickedIds.has(sponsor.id);
        const logo = sponsor.logo_url
            ? `<img src="${P.escapeAttr(sponsor.logo_url)}" alt="" loading="lazy">`
            : `<span class="cms-sponsor-picker-letter">${P.escapeHtml((sponsor.name[0] || '?').toUpperCase())}</span>`;
        const note = viaYear.length ? `in ${viaYear.join(', ')}` : sponsor.years.join(', ');
        const hidden = matches(sponsor, filters[idx] || '') ? '' : ' hidden';
        return `<label class="cms-sponsor-picker-row" for="${id}" data-sponsor-name="${P.escapeAttr(sponsor.name)}"${hidden}>`
            + `<input type="checkbox" id="${id}" data-sponsor-id="${P.escapeAttr(sponsor.id)}"${checked ? ' checked' : ''}${viaYear.length ? ' disabled' : ''} ${P.actionAttrs('toggleBlockListValue', 'change', [idx, 'sponsor_ids', sponsor.id, false], 'checked')}>`
            + `<span class="cms-sponsor-picker-logo">${logo}</span>`
            + `<span class="cms-sponsor-picker-name">${P.escapeHtml(sponsor.name)}</span>`
            + `<span class="cms-sponsor-picker-note">${P.escapeHtml(note)}</span>`
            + '</label>';
    }

    function renderFields(data, idx) {
        const sponsors = sponsorIndex();
        const known = new Set(sponsors.map(sponsor => sponsor.id));
        const pickedIds = new Set(Array.isArray(data.sponsor_ids) ? data.sponsor_ids : []);
        const pickedYears = new Set(Array.isArray(data.years) ? data.years : []);
        const missing = Array.from(pickedIds).filter(id => !known.has(id)).length;
        const missingNote = missing
            ? `<p class="field-hint">${missing} picked sponsor(s) are hidden or have no visible year, so the wall leaves them out.</p>`
            : '';
        const rows = sponsors.map(sponsor => renderSponsorRow(sponsor, idx, pickedIds, pickedYears)).join('');
        return P.textField('Title (optional)', data.heading, idx, 'heading')
            + P.checkboxField('Show sponsors that have no logo yet (as their first letter)', data.show_without_logo !== false, idx, 'show_without_logo')
            + '<div class="cms-sponsor-picker">'
            + '<span class="cms-sponsor-picker-title">Whole years</span>'
            + renderYears(data, idx)
            + '<span class="field-hint">A whole year also shows the sponsors added to that year later.</span>'
            + '<span class="cms-sponsor-picker-title">Single sponsors</span>'
            + `<input type="search" class="cms-sponsor-picker-search" placeholder="Search sponsors" value="${P.escapeAttr(filters[idx] || '')}" ${P.actionAttrs('filterSponsorPicker', 'input', [idx], 'value')}>`
            + (rows ? `<div class="cms-sponsor-picker-list" data-block-idx="${idx}">${rows}</div>` : '')
            + missingNote
            + '<span class="field-hint">Ticked sponsors and whole years show together as one grid, A to Z. Names, logos and years are edited under CMS &gt; Sponsors.</span>'
            + '</div>';
    }

    window.filterSponsorPicker = function (idx, value) {
        filters[idx] = value || '';
        document.querySelectorAll(`.cms-sponsor-picker-list[data-block-idx="${idx}"] .cms-sponsor-picker-row`).forEach(row => {
            row.hidden = !matches({ name: row.getAttribute('data-sponsor-name') || '' }, filters[idx]);
        });
    };

    window.ITGCmsSponsorPicker = { renderFields, resetFilters: () => { filters = {}; } };
})();
