/// <reference types="node" />
// Loads the dynamic form builder's admin scripts (src/apps/dynamic_forms/static/dynamic_forms/js/) into jsdom the way
// the admin change page does: a fixture of the page markup, window.DYNAMIC_FORM_BUILDER, then the classic scripts in
// their template order (builder/boot.js last starts the builder).

import {readRepoFile} from '@/__tests__/core/adminStatic';
import {FIELD_TYPES} from '@/__tests__/core/admin/dynamicForms/fieldTypes';

const JS_ROOT = 'src/apps/dynamic_forms/static/dynamic_forms/js/';

/** The load order the admin template must use (documented for the template owner). */
export const SCRIPT_ORDER = [
  'builder/util.js', 'builder/ids.js', 'builder/store.js', 'builder/text-rules.js', 'builder/validate.js',
  'builder-cards/fields.js', 'builder-cards/config-inputs.js', 'builder-cards/options.js', 'builder-cards/default-input.js',
  'builder-cards/source.js', 'builder-cards/editor.js', 'builder-cards/readonly.js', 'builder-cards/card.js',
  'builder-panels/summary.js', 'builder-panels/palette.js', 'builder-panels/list.js', 'builder-panels/events.js',
  'builder-panels/reorder.js', 'builder-panels/definition.js', 'builder-panels/preview.js',
  'builder/dirty.js', 'builder/tabs.js', 'builder/boot.js',
];

const sources = new Map<string, string>();
const source = (path: string) => {
  if (!sources.has(path)) sources.set(path, readRepoFile(JS_ROOT + path));
  return sources.get(path) as string;
};

export type Item = Record<string, unknown> & {id: string; type: string};

export const shortText = (id: string, label: string, extra: Record<string, unknown> = {}): Item => ({
  id, type: 'short_text', label, help_text: '', placeholder: '', required: false, default: null, error_message: '',
  config: {max_length: 300}, source: 'user_input', account: {profile_field: null, allow_inline_edit: true},
  verification: {mode: 'none', accept_account_verified: true}, ...extra,
});

export const choice = (id: string, label: string, options: Array<[string, string]>, extra: Record<string, unknown> = {}): Item =>
  shortText(id, label, {type: 'single_choice', config: {options: options.map(([optionId, text]) => ({id: optionId, label: text}))}, ...extra});

export const section = (id: string, label: string): Item => ({id, type: 'section', label, text: ''});

export interface MountOptions {
  items?: Item[];
  rawSchema?: string;
  errors?: Record<string, string[]>;
  readOnly?: boolean;
  accessMode?: string;
  settings?: Record<string, unknown>;
  hash?: string;
  /** Markup the admin renders for a Django field error inside the settings panel. */
  settingsError?: boolean;
  /** Extra window.DYNAMIC_FORM_BUILDER keys (reservedIds, unsaved, ...) and preview keys. */
  config?: Record<string, unknown>;
  preview?: Record<string, unknown>;
}

export interface Builder {
  ns: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  form: HTMLFormElement;
  textarea: HTMLTextAreaElement;
  items: () => Item[];
  cards: () => HTMLElement[];
  ids: () => string[];
  card: (id: string) => HTMLElement;
  action: (id: string, action: string) => HTMLButtonElement;
  control: <T extends HTMLElement = HTMLInputElement>(id: string, key: string) => T;
  live: () => string;
}

const pageMarkup = (opts: MountOptions) => `
  <form id="dynamicform_form" method="post" action="/admin/dynamic_forms/dynamicform/1/change/">
    <input type="hidden" name="csrfmiddlewaretoken" value="token">
    <div class="df-tabs">
      <button data-df-tab="questions">Questions</button><button data-df-tab="settings">Settings</button>
      <button data-df-tab="responses">Responses</button><button data-df-tab="preview">Preview</button>
    </div>
    <div data-df-panel="questions"><div id="dynamic-form-builder"><p>Loading the builder...</p></div></div>
    <div data-df-panel="settings">
      <input name="title" id="id_title" value="Project Proposal">
      ${opts.settingsError ? '<ul class="errorlist"><li>This field is required.</li></ul>' : ''}
      <textarea name="description" id="id_description">Send us your idea.</textarea>
      <select name="access_mode" id="id_access_mode">
        <option value="public">Public</option><option value="login_required">Login required</option>
        <option value="restricted">Restricted</option>
      </select>
    </div>
    <div data-df-panel="responses"><p>12 responses</p></div>
    <div data-df-panel="preview"><div id="dynamic-form-builder-preview"></div></div>
    <textarea name="draft_schema" id="id_draft_schema" hidden></textarea>
    <textarea name="draft_settings" id="id_draft_settings" hidden>${JSON.stringify(opts.settings ?? {})}</textarea>
    <input type="hidden" name="draft_revision" value="3">
    <button type="submit" name="_continue">Save</button>
  </form>`;

/** Render the page fixture, configure the builder and run its scripts. */
export function mountBuilder(opts: MountOptions = {}): Builder {
  window.history.replaceState(null, '', `/admin/dynamic_forms/dynamicform/1/change/${opts.hash ?? ''}`);
  window.sessionStorage.clear();
  const schema = opts.rawSchema ?? JSON.stringify({items: opts.items ?? []});
  document.body.innerHTML = pageMarkup(opts);
  (document.getElementById('id_draft_schema') as HTMLTextAreaElement).value = schema;
  (document.getElementById('id_access_mode') as HTMLSelectElement).value = opts.accessMode ?? 'public';
  Object.assign(window, {
    DYNAMIC_FORM_BUILDER: {
      schemaTextareaId: 'id_draft_schema', settingsTextareaId: 'id_draft_settings', rootId: 'dynamic-form-builder',
      fieldTypes: FIELD_TYPES, errors: opts.errors ?? {}, readOnly: Boolean(opts.readOnly), idPrefix: 'q_',
      preview: {frontendUrl: 'http://localhost:5173/', path: '/_block-preview', formSlug: 'project-proposal',
        title: 'Project Proposal', description: 'Send us your idea.', accessMode: opts.accessMode ?? 'public',
        settings: opts.settings ?? {}, ...opts.preview},
      ...opts.config,
    },
  });
  delete (window as unknown as Record<string, unknown>).ITGDynamicFormBuilder;
  SCRIPT_ORDER.forEach((path) => window.eval(source(path)));
  const ns = (window as unknown as {ITGDynamicFormBuilder: Builder['ns']}).ITGDynamicFormBuilder;
  const textarea = document.getElementById('id_draft_schema') as HTMLTextAreaElement;
  const cards = () => [...document.querySelectorAll<HTMLElement>('[data-df-card]')];
  const byKey = <T extends HTMLElement>(key: string) =>
    [...document.querySelectorAll<T>('[data-df-focus-key]')].find((node) => node.getAttribute('data-df-focus-key') === key) as T;
  return {
    ns,
    form: document.getElementById('dynamicform_form') as HTMLFormElement,
    textarea,
    items: () => JSON.parse(textarea.value).items,
    cards,
    ids: () => cards().map((card) => card.getAttribute('data-df-card') as string),
    card: (id) => cards().find((card) => card.getAttribute('data-df-card') === id) as HTMLElement,
    action: (id, action) => byKey<HTMLButtonElement>(`${id}|${action}`),
    control: <T extends HTMLElement = HTMLInputElement>(id: string, key: string) => byKey<T>(`${id}|${key}`),
    live: () => (document.querySelector('[data-df-live]')?.textContent ?? '').replace(/\u00a0$/, ''),
  };
}

export function unmountBuilder() {
  const ns = (window as unknown as {ITGDynamicFormBuilder?: {destroy?: () => void}}).ITGDynamicFormBuilder;
  ns?.destroy?.();
  document.body.replaceChildren();
  window.history.replaceState(null, '', '/');
}

/** Type into a text control (one input event, as the browser sends per keystroke). */
export const typeInto = (control: HTMLInputElement | HTMLTextAreaElement, value: string) => {
  control.value = value;
  control.dispatchEvent(new Event('input', {bubbles: true}));
};

/** Pick a select value or toggle a checkbox (a change event). */
export const choose = (control: HTMLInputElement | HTMLSelectElement, value: string | boolean) => {
  if (typeof value === 'boolean') (control as HTMLInputElement).checked = value;
  else control.value = value;
  control.dispatchEvent(new Event('change', {bubbles: true}));
};

export const press = (target: Element, key: string, init: KeyboardEventInit = {}) => {
  const event = new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true, ...init});
  target.dispatchEvent(event);
  return event;
};

export const paletteButton = (type: string) =>
  document.querySelector<HTMLButtonElement>(`[data-df-action="add"][data-df-type="${type}"]`) as HTMLButtonElement;
