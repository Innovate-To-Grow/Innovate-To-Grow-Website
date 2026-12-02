/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {afterEach, describe, expect, it, vi} from 'vitest';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../../../../..');
const dir = resolve(repoRoot, 'src/apps/event/static/event/js/checkin');
const read = (name: string) => readFileSync(resolve(dir, name), 'utf8');

function setup() {
  document.body.innerHTML = `
    <script id="checkin-console-config" type="application/json">{"scanUrl":"/scan/","statusUrl":"/status/","csrfToken":"t"}</script>
    <div data-checkin-console>
      <form data-scan-form><input data-scan-input><button data-scan-button></button></form>
      <div data-scan-result></div><span data-stat-total></span><span data-stat-scanned></span><span data-stat-remaining></span>
      <div data-sync-status><span data-sync-label></span></div><input data-roster-search><div data-roster-list></div>
      <div data-recent-list></div><button data-refresh-button></button><div data-camera-reader></div>
      <button data-camera-start></button><button data-camera-stop></button><span data-camera-status></span><div data-camera-message></div>
    </div>`;
  const scans: unknown[] = [];
  const resolvers: Array<() => void> = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      const body = url === '/scan/'
        ? {status: 'success', attendee: {name: 'Pat', ticket_code: 'T1'}}
        : {total: 1, scanned: 0, not_checked_in: [{name: 'Pat', ticket_code: 'T1'}], recent: []};
      return new Promise((res) => {
        const done = () => res({ok: true, status: 200, json: async () => body});
        if (url === '/scan/') {
          scans.push(url);
          resolvers.push(done);
        } else done();
      });
    }),
  );
  for (const name of ['checkin_shared.js', 'checkin_ticket_input.js', 'checkin_camera.js', 'checkin_console.js']) {
    window.eval(read(name));
  }
  document.dispatchEvent(new Event('DOMContentLoaded'));
  return {scans, resolvers};
}

const flush = () => new Promise((r) => setTimeout(r, 0));

describe('check-in console duplicate submissions', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('sends one scan when a roster Check In button is clicked twice', async () => {
    const {scans, resolvers} = setup();
    await flush();
    const button = document.querySelector('[data-roster-list] [data-ticket-code]') as HTMLButtonElement;
    expect(button).toBeTruthy();
    button.click();
    button.click();
    expect(scans.length).toBe(1);
    resolvers[0]();
    await flush();
    expect(document.querySelector('[data-scan-result]')?.textContent).toContain('Checked in');
  });
});
