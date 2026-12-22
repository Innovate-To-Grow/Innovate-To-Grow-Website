// Two admin static scripts: the sign-in send guard forgets a request id the server never recorded, and the Material
// text-field layer keeps values that other scripts (date pickers, slug autofill) set on the native input.
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse, readRepoFile} from '@/__tests__/core/adminStatic';

const JS = 'src/apps/core/static/admin/js/';
const STORAGE_KEY = 'i2g_admin_verified_send:sess-hash';

function runWithDataset(source: string, dataset: Record<string, string>) {
  const script = document.createElement('script');
  Object.entries(dataset).forEach(([key, value]) => script.setAttribute(`data-${key}`, value));
  document.head.appendChild(script);
  Object.defineProperty(document, 'currentScript', {configurable: true, get: () => script});
  window.eval(source);
  delete (document as unknown as Record<string, unknown>).currentScript;
}

describe('send-verification.js', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
    fetchMock.mockReset();
    sessionStorage.clear();
  });
  afterEach(() => vi.unstubAllGlobals());

  it('forgets a stored request id the server reports as not found', async () => {
    sessionStorage.setItem(STORAGE_KEY, '11111111-2222-4333-8444-555555555555');
    fetchMock.mockImplementation(async (url: string) =>
      url.includes('/requests/')
        ? jsonResponse(400, {code: 'invalid', detail: 'Send request was not found.'})
        : jsonResponse(200, {challenge_id: 'c1', challenge: {}}),
    );
    document.body.innerHTML =
      '<div class="login-box"><form method="post"><input name="csrfmiddlewaretoken" value="t" type="hidden">' +
      '<input name="email" value="admin@example.com"><button type="submit">Send</button></form></div>';
    runWithDataset(readRepoFile(`${JS}send-verification.js`), {
      'challenge-url': '/admin/send-verification/challenge/',
      'altcha-url': '/static/vendor/altcha/altcha.umd.js',
      'status-url': '/authn/send-verification/requests/00000000-0000-0000-0000-000000000000/',
      'session-key': 'sess-hash',
      'unresolved-request-id': '',
    });
    document.dispatchEvent(new Event('DOMContentLoaded'));
    await flush(30);
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(document.querySelector('.send-verification-status')?.textContent).not.toMatch(/unresolved/);
    // A later submit now asks for a challenge instead of being cancelled.
    document.querySelector('form')!.dispatchEvent(new Event('submit', {bubbles: true, cancelable: true}));
    await flush(30);
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/challenge/'))).toBe(true);
  });
});

describe('material-web-text-field.js', () => {
  it('keeps a native value set by another script when the form is submitted', async () => {
    for (const tag of ['md-outlined-text-field', 'md-outlined-select', 'md-select-option', 'md-switch', 'md-checkbox', 'md-radio']) {
      if (!customElements.get(tag)) customElements.define(tag, class extends HTMLElement {});
    }
    const source = readRepoFile(`${JS}material-web-text-field.js`).replace('return import(url);', 'return Promise.resolve(url);');
    document.body.innerHTML =
      '<div id="main"><form id="f"><input type="text" name="date" id="id_date" value="2026-01-05">' +
      '<input type="text" name="slug" id="id_slug" value=""></form></div>';
    window.eval(source);
    await flush(30);
    const date = document.getElementById('id_date') as HTMLInputElement;
    const slug = document.getElementById('id_slug') as HTMLInputElement;
    expect(date.dataset.i2gMdWired).toBe('1');
    date.value = '2026-12-01'; // DateTimeShortcuts: no event
    slug.value = 'spring-showcase'; // prepopulate.js: no event
    document.getElementById('f')!.dispatchEvent(new Event('submit', {cancelable: true}));
    expect(date.value).toBe('2026-12-01');
    expect(slug.value).toBe('spring-showcase');
  });
});
