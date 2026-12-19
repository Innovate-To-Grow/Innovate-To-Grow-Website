/// <reference types="node" />
// The Winners display page on its own markup, with its five scripts running: the harness of
// winners-display-*-static*.test.ts (src/apps/event/static/event/js/schedule_admin/winners_display_*.js).

import {afterEach, beforeEach, vi} from 'vitest';

import {installPollBackoff, readRepoFile, templateMarkup} from '../../adminStatic';

const TEMPLATE = 'src/apps/event/templates/admin/event/currentprojectschedule/winners_display.html';
export const SCRIPTS = ['frame', 'form', 'custom_html', 'placeholders', 'preview'].map((part) =>
  readRepoFile(`src/apps/event/static/event/js/schedule_admin/winners_display_${part}.js`),
);
export const PREVIEW_URL = '/admin/event/currentprojectschedule/s-1/winners-display/preview/';
export const FRONTEND = 'https://frontend.example';
const DEFAULTS = {
  version: 1,
  heading: 'Winners!',
  show_event_name: true,
  grand: {show: true, style: 'line'},
  award_labels: {},
  tracks: {show: true},
  custom_html: [],
  sizes: {heading: 'default', grand_label: 'default', grand_winner: 'default', track: 'default'},
};
export const SIZE_PARTS = ['heading', 'grand_label', 'grand_winner', 'track'];
/**
 * The Text sizes loop renders once here: its one pass is the heading's (label and errors box), and its {{ field }}
 * holds all four drop-downs, each set to Default.
 */
const sizeSelects = SIZE_PARTS.map((part) => `<select name="size_${part}" id="id_size_${part}">${
  ['small', 'default', 'large', 'extra_large'].map((size) =>
    `<option value="${size}"${size === 'default' ? ' selected' : ''}>${size}</option>`).join('')}</select>`).join('');
/** What a new custom HTML block starts with (the page's <template> row holds it, as Django renders the example). */
export const EXAMPLE = '<!-- Example: a thank-you box. -->\n<div class="itg-well">Thank you!</div>\n';
const POSITIONS = ['before_heading', 'after_heading', 'after_grand_awards', 'between_grand_and_tracks',
  'after_track_winners', 'end_of_section'];
const escapeHtml = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** One custom HTML block's fields as Django renders them (the loop row and the <template> row read the same names). */
const blockFields = (name: (field: string) => string) => ({
  'row.number': '1',
  'row.id': `<input type="hidden" name="${name('id')}" value="saved-1" id="id_${name('id')}">`,
  'row.position': `<select name="${name('position')}" id="id_${name('position')}">${POSITIONS.map((position) =>
    `<option value="${position}"${position === 'end_of_section' ? ' selected' : ''}>${position}</option>`).join('')}</select>`,
  'row.position.id_for_label': `id_${name('position')}`,
  'row.position.html_name': name('position'),
  'row.position.label': 'Position',
  'row.enabled': `<input type="checkbox" name="${name('enabled')}" id="id_${name('enabled')}" checked>`,
  'row.enabled.id_for_label': `id_${name('enabled')}`,
  'row.enabled.label': 'Show this block',
  'row.html': `<textarea name="${name('html')}" id="id_${name('html')}">${escapeHtml(EXAMPLE)}</textarea>`,
  'row.html.id_for_label': `id_${name('html')}`,
  'row.html.html_name': name('html'),
  'row.html.label': 'HTML',
});
export const SAVED = {payload: {event: {id: 's-1', name: 'Fall'}, winners_display: DEFAULTS}, notes: []};

const checkbox = (name: string, checked = true) =>
  `<input type="checkbox" name="${name}" id="id_${name}"${checked ? ' checked' : ''}>`;
const radios = ['line', 'large', 'card']
  .map((style) => `<label><input type="radio" name="grand_style" value="${style}"${style === 'line' ? ' checked' : ''}>${style}</label>`)
  .join('');
export const jsonScript = (id: string, data: unknown) =>
  `<script id="${id}" type="application/json">${JSON.stringify(data)}</script>`;

function pageMarkup(base: string, previewUrl: string, shown: boolean, checked: boolean, maxBlocks: number, vars: Record<string, string>) {
  return templateMarkup(TEMPLATE, 'content', {
    ...blockFields((field) => `custom_html-0-${field}`),
    custom_html_max: String(maxBlocks),
    'form.show_winners': checkbox('show_winners', checked),
    'form.heading': '<input type="text" name="heading" id="id_heading" maxlength="60" value="">',
    'form.show_event_name': checkbox('show_event_name'),
    'form.grand_show': checkbox('grand_show'),
    'form.grand_style': `<div id="id_grand_style">${radios}</div>`,
    'form.tracks_show': checkbox('tracks_show'),
    'row.field': '<input type="text" name="award_label_CAP" id="id_award_label_CAP" maxlength="80" value="">',
    'row.field.html_name': 'award_label_CAP',
    'row.sheet': 'TriCal Engineering Award',
    'row.default': 'Engineering Award',
    'row.source_text': 'From the sheet: TriCal Engineering Award',
    field: sizeSelects,
    'field.id_for_label': 'id_size_heading',
    'field.label': 'Heading',
    'field.html_name': 'size_heading',
    'reveal_confirm.saved': String(shown),
    'reveal_confirm.phrase': shown ? 'hide winners' : 'show winners',
    preview_url: previewUrl,
    frontend_url: base,
    saved_preview: jsonScript('winners-display-saved', SAVED),
    display_defaults: jsonScript('winners-display-defaults', DEFAULTS),
    ...vars,
  });
}

// Each test runs the scripts on a fresh page; the window and its listeners outlive it, so they are removed after.
const windowListeners: Array<[string, EventListenerOrEventListenerObject]> = [];

type PageOptions = {
  bound?: boolean;
  base?: string;
  previewUrl?: string;
  shown?: boolean;
  checked?: boolean;
  /** Whether the page renders one saved custom HTML block (custom_html-0-…); by default it has none. */
  savedBlock?: boolean;
  maxBlocks?: number;
  /** More template values, or other ones (the saved preview, the examples, the synced-info table's one row). */
  vars?: Record<string, string>;
  /** False: the page as an admin who may only view it sees it (its fieldset disabled). */
  canChange?: boolean;
};

/** `shown` is the saved Show winners; `checked` its checkbox as the page renders it (a refused Save differs). */
export function start({
  bound = false,
  base = FRONTEND,
  previewUrl = PREVIEW_URL,
  shown = false,
  checked = shown,
  savedBlock = false,
  maxBlocks = 10,
  vars = {},
  canChange = true,
}: PageOptions = {}) {
  const addListener = window.addEventListener.bind(window);
  vi.spyOn(window, 'addEventListener').mockImplementation((name: string, listener, options) => {
    if (listener) windowListeners.push([name, listener]);
    addListener(name, listener, options);
  });
  document.body.innerHTML = pageMarkup(base, previewUrl, shown, checked, maxBlocks, vars);
  // The markup keeps both branches of each {% if %}: put it in the state an admin with change permission sees.
  if (canChange) document.querySelectorAll('[disabled]').forEach((node) => node.removeAttribute('disabled'));
  // ... and one pass of each {% for %}: the custom HTML loop's row stays only when the test wants a saved block.
  if (!savedBlock) document.querySelector('[data-custom-html-list] [data-custom-html-row]')?.remove();
  const form = document.getElementById('winners-display-form') as HTMLFormElement;
  if (!bound) form.removeAttribute('data-form-bound');
  if (!previewUrl) document.getElementById('winners-display-preview')?.removeAttribute('data-preview-url');
  installPollBackoff();
  SCRIPTS.forEach((script) => window.eval(script));
  const iframe = document.querySelector('[data-preview-frame]') as HTMLIFrameElement;
  const frame = iframe.contentWindow as Window;
  const toFrame = vi.spyOn(frame, 'postMessage').mockImplementation(() => {});
  const nonce = new URL(iframe.getAttribute('src') ?? 'http://x').searchParams.get('nonce') ?? '';
  const fromFrame = (data: Record<string, unknown>, init: MessageEventInit = {}) =>
    window.dispatchEvent(new MessageEvent('message', {origin: FRONTEND, source: frame, data: {nonce, ...data}, ...init}));
  const status = document.querySelector('[data-preview-status]') as HTMLElement;
  const input = (name: string) => form.elements.namedItem(name) as HTMLInputElement;
  const type = (name: string, value: string) => {
    input(name).value = value;
    input(name).dispatchEvent(new Event('input', {bubbles: true}));
  };
  const posted = () => toFrame.mock.calls.map(([message]) => message as {seq: number; payload: unknown});
  const ackLatest = () => fromFrame({type: 'schedule-winners-preview-rendered', seq: posted().at(-1)?.seq});
  return {form, iframe, nonce, status, input, type, fromFrame, toFrame, posted, ackLatest};
}

export const sentHeading = (fetchMock: ReturnType<typeof vi.fn>, call: number) =>
  (fetchMock.mock.calls[call][1].body as FormData).get('heading');

/** Fake timers from a real date (the scripts measure gaps from Date.now), a fetch mock, and a clean window after. */
export function usePageHarness(): {fetch: () => ReturnType<typeof vi.fn>} {
  let fetchMock = vi.fn();

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-18T12:00:00Z'));
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    windowListeners.splice(0).forEach(([name, listener]) => window.removeEventListener(name, listener));
    ['I2GWinnersPreviewFrame', 'I2GWinnersDisplayForm', 'I2GPollBackoff'].forEach((name) =>
      Reflect.deleteProperty(window, name),
    );
    document.body.replaceChildren();
  });

  return {fetch: () => fetchMock};
}
