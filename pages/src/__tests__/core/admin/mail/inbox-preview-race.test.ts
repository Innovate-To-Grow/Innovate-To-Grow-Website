// mail/inbox/js/inbox-preview.js + inbox-reply.js: a slow earlier response never overwrites the later one.
import {afterEach, beforeAll, describe, expect, it, vi} from 'vitest';

import {htmlResponse, type InboxApi, listFragment, loadInbox, mountInbox, row, stubFetch} from '@/__tests__/core/adminStatic/inbox';

let ns: InboxApi;

beforeAll(() => {
  ns = loadInbox();
});

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
  history.replaceState(null, '', '/admin/mail/inbox/');
  document.body.innerHTML = '';
});

function deferred() {
  let resolve!: (r: Response) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return {promise, resolve};
}

describe('inbox loads resolving out of order', () => {
  it('keeps the message opened last in the pane', async () => {
    const root = mountInbox(listFragment([row('1'), row('2')]));
    const rows = root.querySelectorAll('[data-inbox-row]');
    const slow = deferred();
    const fast = deferred();
    stubFetch((url) => (url.includes('/1/') ? slow.promise : fast.promise));

    const first = ns.loadPreview(root, rows[0] as HTMLElement);
    const second = ns.loadPreview(root, rows[1] as HTMLElement);
    fast.resolve(htmlResponse('<p>message two</p>'));
    await second;
    slow.resolve(htmlResponse('<p>message one</p>'));
    await first;

    const content = root.querySelector('#inbox-preview-content') as HTMLElement;
    expect(content.textContent).toContain('message two');
    expect(content.textContent).not.toContain('message one');
    expect(root.querySelector('#inbox-preview-pane')?.classList.contains('is-loading')).toBe(false);
  });

  it('keeps the latest reply form in the reply area', async () => {
    document.body.innerHTML = '<div id="area"></div>';
    const area = document.getElementById('area') as HTMLElement;
    const slow = deferred();
    stubFetch((url) => (url.includes('old') ? slow.promise : Promise.resolve(htmlResponse('<p>new form</p>'))));
    const first = ns.loadReplyForm(area, '/old/');
    await ns.loadReplyForm(area, '/new/');
    slow.resolve(htmlResponse('<p>old form</p>'));
    await first;
    expect(area.textContent).toContain('new form');
  });
});
