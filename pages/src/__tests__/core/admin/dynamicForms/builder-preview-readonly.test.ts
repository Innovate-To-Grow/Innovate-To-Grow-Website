/// <reference types="node" />
// Dynamic form builder: the live preview frame (CMS block-preview postMessage protocol) and read-only mode.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {readRepoFile} from '@/__tests__/core/adminStatic';
import {choice, mountBuilder, press, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

const FRONTEND = 'http://localhost:5173';
const frame = () => document.querySelector<HTMLIFrameElement>('#dynamic-form-builder-preview iframe');
const openPreview = () => (document.querySelector('[data-df-tab="preview"]') as HTMLButtonElement).click();
const message = (data: unknown, origin = FRONTEND, source: Window | null = frame()?.contentWindow ?? null) =>
  window.dispatchEvent(new MessageEvent('message', {data, origin, source}));

function readyPreview(b: ReturnType<typeof mountBuilder>) {
  openPreview();
  const iframe = frame() as HTMLIFrameElement;
  const post = vi.spyOn(iframe.contentWindow as Window, 'postMessage').mockImplementation(() => undefined);
  const nonce = iframe.getAttribute('data-preview-nonce') as string;
  message({type: 'cms-block-preview-ready', nonce});
  return {iframe, post, nonce, b};
}

describe('live preview', () => {
  it('creates the frame only when the Preview tab opens', () => {
    mountBuilder();
    expect(frame()).toBeNull();
    openPreview();
    const src = new URL(frame()?.src as string);
    expect(src.origin + src.pathname).toBe(`${FRONTEND}/_block-preview`);
    expect(src.searchParams.get('nonce')).toMatch(/^[0-9a-f]{36}$/);
    expect(frame()?.title).toBe('Form preview');
  });

  it('answers only its own frame, origin and nonce, posting the draft to the frontend origin', () => {
    const settings = {confirmation: {type: 'redirect', message: 'Custom thanks!', redirect_url: '/thanks'}, allow_save_resume: true,
      submission_limit: {mode: 'one_per_email', field_id: 'q_aaaaaaaa'}, edit_window_hours: 24};
    const b = mountBuilder({settings, accessMode: 'login_required', items: [shortText('q_aaaaaaaa', 'Email'),
      choice('q_cccccccc', 'Track', [['opt_aaaaaa', 'A']])]});
    openPreview();
    const iframe = frame() as HTMLIFrameElement;
    const post = vi.spyOn(iframe.contentWindow as Window, 'postMessage').mockImplementation(() => undefined);
    const nonce = iframe.getAttribute('data-preview-nonce');

    message({type: 'cms-block-preview-ready', nonce}, 'http://evil.example');
    message({type: 'cms-block-preview-ready', nonce}, FRONTEND, window);
    message({type: 'cms-block-preview-ready', nonce: 'other'});
    expect(post).not.toHaveBeenCalled();
    message({type: 'cms-block-preview-ready', nonce});

    expect(post).toHaveBeenCalledTimes(1);
    const [payload, target] = post.mock.calls[0] as unknown as [Record<string, unknown>, string];
    expect(target).toBe(FRONTEND);
    expect(payload).toEqual({type: 'cms-block-preview', nonce, pageCssClass: '', block: {block_type: 'dynamic_form', sort_order: 0, data: {
      form_slug: 'project-proposal', show_title: true, show_description: true, width: 'standard', show_progress: true,
      preview_definition: {
        id: 'preview', slug: 'project-proposal', title: 'Project Proposal', description: 'Send us your idea.',
        status: 'open', status_reason: '', opens_at: null, closes_at: null, closed_message: '',
        access: {mode: 'login_required', requires_login: true, allowed_email_domains: []},
        version: {id: 'preview', number: 0}, items: b.items(), standalone_url: null,
        settings: {confirmation_type: 'redirect', confirmation_message: 'Custom thanks!',
          allow_save_resume: true, allow_response_editing: false, edit_window_hours: 24,
          max_total_upload_mb: 50, submission_limit_mode: 'one_per_email', submission_limit_field_id: 'q_aaaaaaaa'},
      },
    }}});
  });

  it('re-posts (debounced) after builder edits and Django input changes', () => {
    const {post, b} = readyPreview(mountBuilder({items: [shortText('q_aaaaaaaa', 'Email')]}));
    post.mockClear();
    b.action('q_aaaaaaaa', 'toggle').click();
    typeInto(b.control('q_aaaaaaaa', 'label'), 'Work email');
    typeInto(b.control('q_aaaaaaaa', 'label'), 'Work email address');
    typeInto(document.getElementById('id_title') as HTMLInputElement, 'Renamed form');
    expect(post).not.toHaveBeenCalled();

    vi.advanceTimersByTime(300);

    expect(post).toHaveBeenCalledTimes(1);
    const definition = (post.mock.calls[0][0] as {block: {data: {preview_definition: Record<string, unknown>}}}).block.data.preview_definition;
    expect(definition.title).toBe('Renamed form');
    expect((definition.items as Array<{label: string}>)[0].label).toBe('Work email address');
  });

  it('resizes from the frame, switches device widths and reloads with a new nonce', () => {
    const {iframe, nonce} = readyPreview(mountBuilder());
    message({type: 'cms-block-preview-resize', nonce, height: 912.2});
    expect(iframe.style.height).toBe('913px');
    message({type: 'cms-block-preview-resize', nonce, height: 99999});
    expect(iframe.style.height).toBe('6000px');

    const holder = document.querySelector('[data-df-preview-frame]') as HTMLElement;
    const device = (name: string) => document.querySelector(`[data-df-device="${name}"]`) as HTMLButtonElement;
    expect([holder.style.width, device('desktop').getAttribute('aria-pressed')]).toEqual(['100%', 'true']);
    device('mobile').click();
    expect([holder.style.width, device('mobile').getAttribute('aria-pressed'), device('desktop').getAttribute('aria-pressed')])
      .toEqual(['375px', 'true', 'false']);
    device('tablet').click();
    expect(holder.style.width).toBe('768px');

    (document.querySelector('[data-df-preview-action="reload"]') as HTMLButtonElement).click();
    expect(frame()).not.toBe(iframe);
    expect(frame()?.getAttribute('data-preview-nonce')).not.toBe(nonce);
  });

  it('falls back to posting shortly after the frame loads when no ready message comes', () => {
    mountBuilder();
    openPreview();
    const iframe = frame() as HTMLIFrameElement;
    const post = vi.spyOn(iframe.contentWindow as Window, 'postMessage').mockImplementation(() => undefined);
    iframe.dispatchEvent(new Event('load'));
    vi.advanceTimersByTime(300);
    expect(post).toHaveBeenCalledWith(expect.objectContaining({type: 'cms-block-preview'}), FRONTEND);
  });
});

describe('preview inputs', () => {
  it('uses the unsaved settings controls ahead of the hidden draft', () => {
    const b = mountBuilder({settings: {max_total_upload_mb: 50, confirmation: {type: 'message'}, allow_save_resume: true}});
    document.querySelector('[data-df-panel="settings"]')!.insertAdjacentHTML('beforeend', [
      '<input type="number" name="max_total_upload_mb" id="id_max_total_upload_mb" value="50">',
      '<input type="number" id="id_edit_window_hours" value="12">',
      '<select id="id_confirmation_type"><option value="redirect">Redirect</option></select>',
      '<textarea id="id_confirmation_message">Unsaved thanks!</textarea>',
      '<input type="checkbox" id="id_allow_save_resume"><input type="checkbox" id="id_allow_response_editing" checked>',
      '<input id="id_limit_mode" value="one_per_email"><input id="id_limit_field_id" value="q_mail">',
      '<input id="id_allowed_email_domains" value="@Example.org, EXAMPLE.org school.edu">',
    ].join(''));
    typeInto(document.getElementById('id_max_total_upload_mb') as HTMLInputElement, '1');
    const {post} = readyPreview(b);
    expect(post.mock.calls[0][0]).toMatchObject({block: {data: {preview_definition: {
      access: {allowed_email_domains: ['example.org', 'school.edu']},
      settings: {max_total_upload_mb: 1, edit_window_hours: 12, confirmation_type: 'redirect', confirmation_message: 'Unsaved thanks!',
        allow_save_resume: false, allow_response_editing: true, submission_limit_mode: 'one_per_email',
        submission_limit_field_id: 'q_mail'},
    }}}});
  });

  it('frames only an http(s) frontend and always posts a slug the block accepts', () => {
    const b = mountBuilder({preview: {frontendUrl: 'javascript:alert(1)//', formSlug: ''}});
    openPreview();
    const iframe = frame() as HTMLIFrameElement;
    const origin = window.location.origin;
    expect(new URL(iframe.src).origin).toBe(origin);
    const post = vi.spyOn(iframe.contentWindow as Window, 'postMessage').mockImplementation(() => undefined);
    message({type: 'cms-block-preview-ready', nonce: iframe.getAttribute('data-preview-nonce')}, origin);
    const [payload, target] = post.mock.calls[0] as unknown as [{block: {data: {form_slug: string}}}, string];
    expect([target, payload.block.data.form_slug]).toEqual([origin, 'preview']);

    document.querySelector('[data-df-panel="settings"]')?.append(Object.assign(document.createElement('input'), {
      id: 'id_slug', name: 'slug', value: ' Team-Signup '}));
    expect(b.ns.definition.build(b.ns.instance).slug).toBe('team-signup');
  });
});

describe('read-only mode', () => {
  it('shows the questions without any editing control and never touches the schema', () => {
    const b = mountBuilder({readOnly: true, items: [choice('q_cccccccc', 'Track', [['opt_aaaaaa', 'Design']], {required: true}),
      shortText('q_aaaaaaaa', 'Name')]});
    const raw = b.textarea.value;

    expect(document.querySelector('[data-df-palette]')).toBeNull();
    expect(document.querySelector('[data-df-drag-handle]')).toBeNull();
    for (const action of ['move-up', 'move-down', 'duplicate', 'delete']) expect(b.action('q_cccccccc', action)).toBeUndefined();
    expect(b.action('q_cccccccc', 'toggle').textContent).toBe('Details');

    b.action('q_cccccccc', 'toggle').click();
    const body = b.card('q_cccccccc').querySelector('.df-card__body') as HTMLElement;
    expect(body.querySelectorAll('input, select, textarea')).toHaveLength(0);
    expect([...body.querySelectorAll('dt')].map((node) => node.textContent)).toEqual(['Answer type', 'Required']);
    expect(body.querySelector('.df-readonly__list')?.textContent).toBe('Design opt_aaaaaa');
    press(b.card('q_cccccccc'), 'ArrowDown', {altKey: true});
    expect(b.ids()).toEqual(['q_cccccccc', 'q_aaaaaaaa']);
    expect(b.textarea.value).toBe(raw);
    expect(document.querySelector('.df-toolbar')?.textContent).toContain('Read only');
  });
});

describe('stylesheet', () => {
  const CSS = 'src/apps/dynamic_forms/static/dynamic_forms/css/builder/';

  it('imports its parts and uses only Material tokens the admin defines for light and dark mode', () => {
    const parts = [...readRepoFile(`${CSS}builder.css`).matchAll(/@import "\.\/([a-z]+\.css)\?v=\d+";/g)].map((match) => match[1]);
    expect(parts).toEqual(['tabs.css', 'layout.css', 'actions.css', 'cards.css', 'fields.css', 'preview.css']);
    const tokens = readRepoFile('src/apps/core/static/admin/css/material/google-material-admin-tokens.css');
    const defined = new Set([...tokens.matchAll(/(--md-sys-[a-z-]+)\s*:/g)].map((match) => match[1]));
    const used = parts.flatMap((part) => [...readRepoFile(CSS + part).matchAll(/var\((--md-sys-[a-z-]+)/g)].map((match) => match[1]));
    expect(used.length).toBeGreaterThan(10);
    expect([...new Set(used)].filter((token) => !defined.has(token))).toEqual([]);
  });
});
