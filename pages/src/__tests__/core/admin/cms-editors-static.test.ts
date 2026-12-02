/// <reference types="node" />
// CMS admin editor scripts (src/apps/cms/static/cms/js/), evaluated in jsdom like the admin loads them.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse, readRepoFile} from '@/__tests__/core/adminStatic';

const fetchMock = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

const type = (input: HTMLInputElement, value: string) => {
  input.value = value;
  input.dispatchEvent(new Event('input', {bubbles: true}));
};

describe('page route editor (field-editors/cms-route-editor.js)', () => {
  function mountRouteEditor(route: string) {
    document.body.innerHTML = `<form><div class="form-row"><input id="id_route" data-role="cms-route-source"></div></form>`;
    const source = document.getElementById('id_route') as HTMLInputElement;
    source.value = route;
    Object.assign(window, {CMS_ROUTE_EDITOR: {checkUrl: '/admin/cms/cmspage/route-conflict/'}});
    fetchMock.mockImplementation(async (url: string) => {
      const checked = new URL(url).searchParams.get('route');
      return jsonResponse(200, {is_valid: true, has_conflict: false, normalized_route: checked});
    });
    window.eval(readRepoFile('src/apps/cms/static/cms/js/field-editors/cms-route-editor.js'));
    return {
      source,
      segments: () => [...document.querySelectorAll<HTMLInputElement>('.cms-route-segment-input')],
      values: () => [...document.querySelectorAll<HTMLInputElement>('.cms-route-segment-input')].map((i) => i.value),
      preview: () => document.querySelector('.cms-route-preview')?.textContent,
    };
  }

  it('submits the route without a removed segment', async () => {
    const editor = mountRouteEditor('/events/2024/schedule');

    document.querySelectorAll<HTMLButtonElement>('.cms-route-remove')[1].click();

    expect(editor.values()).toEqual(['events', 'schedule']);
    expect(editor.source.value).toBe('/events/schedule');
    expect(editor.preview()).toBe('/events/schedule');
    await vi.advanceTimersByTimeAsync(300);
    expect(new URL(fetchMock.mock.calls.at(-1)?.[0]).searchParams.get('route')).toBe('/events/schedule');
  });

  it('keeps the following segments when one is cleared and retyped', async () => {
    const editor = mountRouteEditor('/a/old/c');
    const middle = editor.segments()[1];

    type(middle, '');
    expect(editor.source.value).toBe('/a/c');
    type(middle, 'new');
    expect(editor.values()).toEqual(['a', 'new', 'c']);
    expect(editor.source.value).toBe('/a/new/c');

    middle.dispatchEvent(new Event('blur'));
    expect(editor.values()).toEqual(['a', 'new', 'c']);
    expect(editor.source.value).toBe('/a/new/c');
    await vi.advanceTimersByTimeAsync(300);
    await flush();
    expect(editor.source.value).toBe('/a/new/c');
  });

  it('removes the right segment after an earlier one was emptied', () => {
    const editor = mountRouteEditor('/a/b/c');

    type(editor.segments()[0], '');
    document.querySelectorAll<HTMLButtonElement>('.cms-route-remove')[1].click();

    expect(editor.values()).toEqual(['c']);
    expect(editor.source.value).toBe('/c');
  });

  it('ignores a conflict answer for a route that has been edited since', async () => {
    let answer: (value: Response) => void = () => {};
    const editor = mountRouteEditor('/a/b');
    await vi.advanceTimersByTimeAsync(300);
    fetchMock.mockImplementationOnce(() => new Promise<Response>((resolve) => (answer = resolve)));
    type(editor.segments()[1], 'bc');
    await vi.advanceTimersByTimeAsync(300);
    type(editor.segments()[1], 'bcd');

    answer(jsonResponse(200, {is_valid: true, has_conflict: true, normalized_route: '/a/bc', message: 'Taken'}));
    await flush();

    expect(editor.source.value).toBe('/a/bcd');
    expect(document.querySelector('.cms-route-status')?.textContent).not.toBe('Taken');
  });
});

describe('redirect conflict check (field-editors/route-redirect-admin.js)', () => {
  const answers: Array<(body: object) => void> = [];
  const ok = (source_path: string, message = 'Available') => ({is_valid: true, has_conflict: false, source_path, message});

  function mountRedirectForm() {
    document.body.innerHTML =
      '<input id="id_source_path" data-role="route-redirect-source"><div id="route-redirect-conflict-status"></div>' +
      '<select id="id_destination_path"><option value="/about" selected>About</option></select>';
    Object.assign(window, {ROUTE_REDIRECT_ADMIN: {checkUrl: '/admin/cms/routeredirect/conflict-check/'}});
    answers.length = 0;
    fetchMock.mockImplementation(
      () => new Promise<Response>((resolve) => answers.push((body) => resolve(jsonResponse(200, body)))),
    );
    window.eval(readRepoFile('src/apps/cms/static/cms/js/field-editors/route-redirect-admin.js'));
    const source = document.getElementById('id_source_path') as HTMLInputElement;
    source.focus();
    return {source, status: document.getElementById('route-redirect-conflict-status') as HTMLElement};
  }

  it('does not rewrite the source path under the admin who is typing it', async () => {
    const {source} = mountRedirectForm();

    type(source, '/news/');
    await vi.advanceTimersByTimeAsync(250);
    answers[0](ok('/news'));
    await flush();
    type(source, `${source.value}2024`);

    expect(source.value).toBe('/news/2024');
  });

  it('shows the normalised path once the admin has left the field', async () => {
    const {source} = mountRedirectForm();

    type(source, '/blog/');
    source.blur();
    source.dispatchEvent(new Event('change', {bubbles: true}));
    await vi.advanceTimersByTimeAsync(250);
    answers[0](ok('/blog'));
    await flush();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(source.value).toBe('/blog');
  });

  it('ignores an answer that arrives after a newer check', async () => {
    const {source, status} = mountRedirectForm();
    type(source, '/a');
    await vi.advanceTimersByTimeAsync(250);
    type(source, '/ab');
    await vi.advanceTimersByTimeAsync(250);
    source.blur();

    answers[1]({is_valid: true, has_conflict: true, source_path: '/ab', message: 'Taken'});
    await flush();
    answers[0](ok('/a'));
    await flush();

    expect(status.textContent).toBe('Taken');
    expect(source.value).toBe('/ab');
  });
});

describe('asset picker upload (block-editor/assets.js)', () => {
  it('sends one upload while the first one is in flight', async () => {
    let finishUpload: (value: Response) => void = () => {};
    fetchMock.mockImplementation(async (_url: string, init?: RequestInit) =>
      init?.method === 'POST' ? new Promise<Response>((done) => (finishUpload = done)) : jsonResponse(200, {assets: []}),
    );
    Object.assign(window, {CMS_ASSET_MANAGER: {listUrl: '/assets/', uploadUrl: '/assets/upload/', allowedExtensions: ['pdf']}});
    window.eval(readRepoFile('src/apps/cms/static/cms/js/block-editor/asset-helpers.js'));
    window.eval(readRepoFile('src/apps/cms/static/cms/js/block-editor/assets.js'));
    (window as unknown as {openCmsAssetPicker: (target: object) => void}).openCmsAssetPicker({kind: 'url', filter: 'any'});
    const fileInput = document.getElementById('cms-asset-upload-file') as HTMLInputElement;
    Object.defineProperty(fileInput, 'files', {value: [new File(['%PDF'], 'report.pdf')]});
    const button = document.getElementById('cms-asset-upload-submit') as HTMLButtonElement;
    const uploads = () => fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST');

    button.click();
    button.click();

    expect(uploads()).toHaveLength(1);
    expect([button.disabled, button.textContent]).toEqual([true, 'Uploading...']);
    finishUpload(jsonResponse(400, {detail: 'Upload failed on the server.'}));
    await flush(30);
    expect([button.disabled, button.textContent]).toEqual([false, 'Upload and insert']);
    expect(document.getElementById('cms-asset-error')?.textContent).toBe('Upload failed on the server.');
    button.click();
    expect(uploads()).toHaveLength(2);
  });
});
