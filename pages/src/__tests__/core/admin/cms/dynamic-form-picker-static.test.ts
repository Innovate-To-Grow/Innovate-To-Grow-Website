/// <reference types="node" />
// The Dynamic Form block picker (block-pickers/dynamic-form-picker.js) inside the real CMS page editor scripts,
// evaluated in jsdom like the admin loads them, with the CSP action dispatcher wiring the controls.

import {afterEach, beforeAll, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse, readRepoFile} from '@/__tests__/core/adminStatic';

const JS = 'src/apps/cms/static/cms/js/';
const EDITOR_SCRIPTS = [
  'block-editor/primitives.js',
  'block-editor/block-preview.js',
  'block-pickers/dynamic-form-picker.js',
  'block-editor/renderers.js',
  'block-editor/live-preview.js',
  'block-editor/cms-block-editor.js',
];
const SCHEMAS = {
  rich_text: {required: ['body_html'], optional: ['heading', 'heading_level']},
  dynamic_form: {required: ['form_slug'], optional: ['show_title', 'show_description', 'width', 'show_progress']},
};
const DEFAULTS = {show_title: true, show_description: true, width: 'standard', show_progress: true};

type Form = {slug: string; title: string; status: string; status_label: string; change_url: string; responses_url: string | null};
const form = (slug: string, extra: Partial<Form> = {}): Form => ({
  slug,
  title: slug.replace(/-/g, ' '),
  status: 'open',
  status_label: 'Open',
  change_url: `/admin/dynamic_forms/dynamicform/${slug}/change/`,
  responses_url: null,
  ...extra,
});
const extension = (forms: Form[]) => ({
  forms,
  add_url: '/admin/dynamic_forms/dynamicform/add/',
  options_url: '/admin/dynamic_forms/dynamicform/picker-options/',
});

const fetchMock = vi.fn();

beforeAll(() => window.eval(readRepoFile('src/apps/core/static/admin/js/csp-actions.js')));

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

function mountEditor(blocks: object[], extensions: object = {dynamic_form: extension([form('apply')])}) {
  document.body.innerHTML =
    '<div id="cms-blocks-container"></div><select id="cms-add-block-type"><option value="">--</option></select>' +
    '<textarea id="json-editor"></textarea><textarea id="id_blocks_json"></textarea>';
  Object.assign(window, {
    CMS_BLOCK_SCHEMAS: SCHEMAS,
    CMS_BLOCK_TYPE_CHOICES: [['rich_text', 'Rich Text'], ['dynamic_form', 'Dynamic Form']],
    CMS_INITIAL_BLOCKS: blocks,
    CMS_BLOCK_EXTENSIONS: extensions,
    CMS_ROUTE_EDITOR: {},
  });
  EDITOR_SCRIPTS.forEach((path) => window.eval(readRepoFile(JS + path)));
}

const stored = () => JSON.parse((document.getElementById('id_blocks_json') as HTMLTextAreaElement).value);
const formSelect = (idx = 0) => document.getElementById(`cms-dynamic-form-${idx}`) as HTMLSelectElement;
const optionLabels = (idx = 0) => [...formSelect(idx).options].map((option) => option.textContent);
const linkTexts = () => [...document.querySelectorAll('.cms-dynamic-form-links a')].map((a) => a.textContent);
const change = (element: HTMLInputElement | HTMLSelectElement, value: string) => {
  element.value = value;
  element.dispatchEvent(new Event('change', {bubbles: true}));
};
const dynamicBlock = (data: object) => ({block_type: 'dynamic_form', sort_order: 0, admin_label: '', data});

describe('Dynamic Form block picker', () => {
  it('adds a block with the presentation defaults and no form yet', () => {
    // jsdom has no layout (no scrollIntoView): the editor scrolls the new block into view.
    Element.prototype.scrollIntoView ??= () => undefined;
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => undefined);
    mountEditor([]);
    change(document.getElementById('cms-add-block-type') as HTMLSelectElement, 'dynamic_form');
    (window as unknown as {addBlock: () => void}).addBlock();

    expect(stored()).toEqual([{...dynamicBlock({form_slug: '', ...DEFAULTS})}]);
    expect(optionLabels()).toEqual(['— select a form —', 'apply (apply) — Open']);
    expect(document.querySelector('.cms-dynamic-form-status')?.textContent).toBe('Pick the form this block shows.');
    expect(linkTexts()).toEqual(['Create new form']);
  });

  it('selects a form, shows its status and opens related admin pages in a new tab', () => {
    const responses = '/admin/dynamic_forms/dynamicformresponse/?form=1';
    mountEditor([dynamicBlock({form_slug: '', ...DEFAULTS})], {
      dynamic_form: extension([form('apply'), form('intake', {status: 'draft', status_label: 'Draft', responses_url: responses})]),
    });

    change(formSelect(), 'intake');

    expect(stored()[0].data.form_slug).toBe('intake');
    expect(document.querySelector('.cms-dynamic-form-status')?.textContent).toContain('Status: Draft.');
    // The status line describes the select (screen readers announce it with the field).
    const status = document.getElementById(formSelect().getAttribute('aria-describedby') ?? '');
    expect(status?.textContent).toBe('Status: Draft. Visitors can respond only while the form is open.');
    expect(linkTexts()).toEqual(['Create new form', 'Edit selected form', 'View responses']);
    for (const link of document.querySelectorAll<HTMLAnchorElement>('.cms-dynamic-form-links a')) {
      expect([link.target, link.rel]).toEqual(['_blank', 'noopener']);
    }
    expect(document.querySelector<HTMLAnchorElement>('.cms-dynamic-form-links a:last-child')?.getAttribute('href')).toBe(responses);

    change(formSelect(), 'apply');
    expect(linkTexts()).toEqual(['Create new form', 'Edit selected form']);
  });

  it('keeps a stored slug that matches no form visible as unknown', () => {
    mountEditor([dynamicBlock({form_slug: 'Old-Form', ...DEFAULTS})]);

    expect(optionLabels().at(-1)).toBe('Unknown form (old-form) — pick another');
    expect(formSelect().value).toBe('old-form');
    expect(document.querySelector('.cms-dynamic-form-status')?.textContent).toContain('No dynamic form has the slug "old-form"');
  });

  it('stores the presentation options the editor changes', () => {
    mountEditor([dynamicBlock({form_slug: 'apply', ...DEFAULTS})]);

    change(document.querySelector('select[data-admin-args=\'[0,"width"]\']') as HTMLSelectElement, 'wide');
    (document.getElementById('cb-0-show_progress') as HTMLInputElement).click();

    expect(stored()[0].data).toEqual({...DEFAULTS, form_slug: 'apply', width: 'wide', show_progress: false});
  });

  it('refreshes the form list without touching unsaved edits of other blocks', async () => {
    mountEditor([
      {block_type: 'rich_text', sort_order: 0, admin_label: '', data: {body_html: '<p>x</p>', heading: ''}},
      {...dynamicBlock({form_slug: 'team-signup', ...DEFAULTS}), sort_order: 1},
    ]);
    const heading = document.getElementById('cms-field-0-heading') as HTMLInputElement;
    heading.value = 'Unsaved heading';
    heading.dispatchEvent(new Event('input', {bubbles: true}));
    fetchMock.mockResolvedValue(jsonResponse(200, {forms: [form('apply'), form('team-signup')]}));

    (document.querySelector('.cms-dynamic-form-refresh') as HTMLButtonElement).click();
    await flush(50);

    expect(fetchMock).toHaveBeenCalledWith('/admin/dynamic_forms/dynamicform/picker-options/', expect.objectContaining({credentials: 'same-origin'}));
    expect(optionLabels(1)).toEqual(['— select a form —', 'apply (apply) — Open', 'team signup (team-signup) — Open']);
    expect(formSelect(1).value).toBe('team-signup');
    expect(linkTexts()).toContain('Edit selected form');
    expect(document.querySelector('.cms-dynamic-form-refresh-note')?.textContent).toBe('The form list is up to date.');
    expect((document.getElementById('cms-field-0-heading') as HTMLInputElement).value).toBe('Unsaved heading');
    expect(stored()[0].data.heading).toBe('Unsaved heading');
  });

  it('keeps the old list and says so when the refresh fails', async () => {
    mountEditor([dynamicBlock({form_slug: 'apply', ...DEFAULTS})]);
    fetchMock.mockResolvedValue(jsonResponse(403, {detail: 'Forbidden'}));

    (document.querySelector('.cms-dynamic-form-refresh') as HTMLButtonElement).click();
    await flush(50);

    expect(optionLabels()).toEqual(['— select a form —', 'apply (apply) — Open']);
    expect(document.querySelector('.cms-dynamic-form-refresh-note')?.textContent).toBe(
      'The form list could not be refreshed. Try again.',
    );
  });

  it('never turns a non-relative URL into a link', () => {
    mountEditor([dynamicBlock({form_slug: 'apply', ...DEFAULTS})], {
      dynamic_form: {...extension([form('apply', {change_url: 'javascript:alert(1)', responses_url: '//evil.example/'})]), add_url: 'https://evil.example/'},
    });

    expect(linkTexts()).toEqual([]);
  });

  it('says dynamic forms are unavailable without the extension context', () => {
    mountEditor([dynamicBlock({form_slug: 'apply', ...DEFAULTS})], {});

    expect(document.getElementById('cms-blocks-container')?.textContent).toContain(
      'Dynamic forms are not available on this site. This block points at "apply".',
    );
    expect(formSelect()).toBeNull();
  });
});
