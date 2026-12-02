/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {afterEach, describe, expect, it, vi} from 'vitest';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../../../../..');
const script = readFileSync(
  resolve(repoRoot, 'src/apps/event/static/event/js/event_admin/registration_detail_panels.js'),
  'utf8',
);

type Deferred = {resolve: (body: unknown) => void; url: string};

function setup() {
  window.history.pushState({}, '', '/admin/event/eventregistration/add/');
  document.body.innerHTML = `
    <div class="field-row"><div class="field-member"></div></div>
    <select name="member"><option value=""></option><option value="a">A</option><option value="b">B</option></select>`;
  const pending: Deferred[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => new Promise((res) => pending.push({url, resolve: (body) => res({ok: true, json: async () => body})}))),
  );
  window.eval(script);
  window.dispatchEvent(new Event('load'));
  return {pending, select: document.querySelector('select') as HTMLSelectElement};
}

const flush = () => new Promise((r) => setTimeout(r, 0));

describe('registration detail panels', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows the latest selection when responses arrive out of order', async () => {
    const {pending, select} = setup();
    select.value = 'a';
    select.dispatchEvent(new Event('change'));
    select.value = 'b';
    select.dispatchEvent(new Event('change'));
    pending[1].resolve({name: 'Member B'});
    await flush();
    pending[0].resolve({name: 'Member A'});
    await flush();
    const panel = document.getElementById('member-info-panel') as HTMLElement;
    expect(panel.textContent).toContain('Member B');
    expect(panel.textContent).not.toContain('Member A');
  });

  it('stays hidden when cleared before a response arrives', async () => {
    const {pending, select} = setup();
    select.value = 'a';
    select.dispatchEvent(new Event('change'));
    select.value = '';
    select.dispatchEvent(new Event('change'));
    pending[0].resolve({name: 'Member A'});
    await flush();
    expect((document.getElementById('member-info-panel') as HTMLElement).style.display).toBe('none');
  });
});
