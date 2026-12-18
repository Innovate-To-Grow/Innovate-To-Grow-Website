/// <reference types="node" />
// Per-block preview (block-editor/block-preview.js): block types register a preview-data loader; the Dynamic Form picker
// (block-pickers/dynamic-form-picker.js) registers one that posts the draft definition of the block's form (fetched with
// the admin session) as data.preview_definition. Every other block posts as before.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse, readRepoFile} from '@/__tests__/core/adminStatic';

const FRONTEND = 'https://frontend.test';
const NONCE = 'preview-nonce';
const DEFINITION_URL = '/admin/dynamic_forms/dynamicform/preview-definition/?slug=';

type Block = {block_type: string; sort_order: number; data: Record<string, unknown>};
type PreviewApi = {
  initIframes: (blocks: Block[]) => void;
  updatePreview: (idx: number, block: Block) => void;
};
type PreviewWindow = Window & {CMS_BLOCK_EXTENSIONS?: unknown; ITGCmsBlockPreviewData?: Record<string, unknown>};

const fetchMock = vi.fn();
const previewWindow = window as unknown as PreviewWindow;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete previewWindow.CMS_BLOCK_EXTENSIONS;
  delete previewWindow.ITGCmsBlockPreviewData;
  document.body.replaceChildren();
});

function mountPreview(blocks: Block[], {picker = true, extensions = {}}: {picker?: boolean; extensions?: object} = {}) {
  const iframe = document.createElement('iframe');
  iframe.className = 'cms-bp-iframe';
  iframe.setAttribute('src', `${FRONTEND}/_block-preview?nonce=${NONCE}`);
  iframe.setAttribute('data-block-idx', '0');
  iframe.setAttribute('data-preview-nonce', NONCE);
  document.body.append(iframe);
  const posted = vi.spyOn(iframe.contentWindow as Window, 'postMessage').mockImplementation(() => undefined);
  previewWindow.CMS_BLOCK_EXTENSIONS = extensions;
  window.eval(readRepoFile('src/apps/cms/static/cms/js/block-editor/block-preview.js'));
  if (picker) window.eval(readRepoFile('src/apps/cms/static/cms/js/block-pickers/dynamic-form-picker.js'));
  const api = (window as unknown as {ITGCmsBlockPreview: PreviewApi}).ITGCmsBlockPreview;
  api.initIframes(blocks);
  window.dispatchEvent(
    new MessageEvent('message', {
      data: {type: 'cms-block-preview-ready', nonce: NONCE},
      origin: FRONTEND,
      source: iframe.contentWindow,
    }),
  );
  const sentBlocks = () => posted.mock.calls.map(([message]) => (message as {block: Block}).block);
  return {api, posted, sentBlocks};
}

const formBlock = (data: Record<string, unknown>): Block => ({block_type: 'dynamic_form', sort_order: 0, data});

describe('dynamic_form block preview', () => {
  it('posts the block with the draft definition of its form', async () => {
    const definition = {slug: 'apply', title: 'Apply', status: 'open', items: [{id: 'q_1', type: 'short_text'}]};
    fetchMock.mockResolvedValue(jsonResponse(200, definition));
    const {posted, sentBlocks} = mountPreview([formBlock({form_slug: ' Apply ', width: 'wide'})]);

    expect(posted).not.toHaveBeenCalled();
    await flush(50);

    expect(fetchMock).toHaveBeenCalledWith(`${DEFINITION_URL}apply`, expect.objectContaining({credentials: 'same-origin'}));
    expect(sentBlocks()).toEqual([
      {block_type: 'dynamic_form', sort_order: 0, data: {form_slug: ' Apply ', width: 'wide', preview_definition: definition}},
    ]);
    expect(posted.mock.calls[0][1]).toBe(FRONTEND);
  });

  it("uses the form's own preview URL when the picker lists it, but never an off-site one", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, {slug: 'apply'}));
    const preview = '/admin/dynamic_forms/dynamicform/preview-definition/?slug=apply&v=2';
    const forms = [
      {slug: 'apply', title: 'Apply', status: 'open', preview_url: preview},
      {slug: 'intake', title: 'Intake', status: 'draft', preview_url: 'https://evil.example/definition'},
    ];
    const {api} = mountPreview([formBlock({form_slug: 'apply'})], {extensions: {dynamic_form: {forms}}});
    await flush(50);
    api.updatePreview(0, formBlock({form_slug: 'intake'}));
    await flush(50);

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([preview, `${DEFINITION_URL}intake`]);
  });

  it.each([
    ['a failed request', () => fetchMock.mockResolvedValue(jsonResponse(404, {detail: 'Not found.'}))],
    ['a network error', () => fetchMock.mockRejectedValue(new TypeError('offline'))],
    ['a non-object answer', () => fetchMock.mockResolvedValue(jsonResponse(200, ['not', 'a', 'definition']))],
    ['an HTML answer (expired admin session)', () => fetchMock.mockResolvedValue(new Response('<html>Log in</html>'))],
  ])('posts the block unchanged after %s', async (_label, answer) => {
    answer();
    const {sentBlocks} = mountPreview([formBlock({form_slug: 'apply'})]);
    await flush(50);

    expect(sentBlocks()).toEqual([formBlock({form_slug: 'apply'})]);
  });

  it('does not fetch for a block without a form', () => {
    const {sentBlocks} = mountPreview([formBlock({form_slug: ''})]);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(sentBlocks()).toEqual([formBlock({form_slug: ''})]);
  });

  it('only posts the newest edit when an older definition arrives late', async () => {
    const answers: Array<(response: Response) => void> = [];
    fetchMock.mockImplementation(() => new Promise<Response>((resolve) => answers.push(resolve)));
    const {api, sentBlocks} = mountPreview([formBlock({form_slug: 'apply'})]);
    api.updatePreview(0, formBlock({form_slug: 'intake'}));

    answers[1](jsonResponse(200, {slug: 'intake'}));
    await flush(50);
    answers[0](jsonResponse(200, {slug: 'apply'}));
    await flush(50);

    expect(sentBlocks()).toEqual([formBlock({form_slug: 'intake', preview_definition: {slug: 'intake'}})]);
  });

  it('posts other block types right away without fetching', () => {
    const block = {block_type: 'rich_text', sort_order: 0, data: {body_html: '<p>Hi</p>'}};
    const {sentBlocks} = mountPreview([block]);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(sentBlocks()).toEqual([block]);
  });

  it('posts a dynamic_form block unchanged when no loader is registered', () => {
    const {sentBlocks} = mountPreview([formBlock({form_slug: 'apply'})], {picker: false});

    expect(fetchMock).not.toHaveBeenCalled();
    expect(sentBlocks()).toEqual([formBlock({form_slug: 'apply'})]);
  });

  it('posts the block unchanged when its loader throws or rejects', async () => {
    const {api, posted, sentBlocks} = mountPreview([{block_type: 'rich_text', sort_order: 0, data: {}}], {picker: false});
    previewWindow.ITGCmsBlockPreviewData = {
      broken: () => {
        throw new Error('boom');
      },
      rejecting: () => Promise.reject(new Error('boom')),
    };
    posted.mockClear();

    api.updatePreview(0, {block_type: 'broken', sort_order: 0, data: {a: 1}});
    api.updatePreview(0, {block_type: 'rejecting', sort_order: 0, data: {b: 2}});
    await flush(50);

    expect(sentBlocks().map((block) => block.data)).toEqual([{a: 1}, {b: 2}]);
  });
});
