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
