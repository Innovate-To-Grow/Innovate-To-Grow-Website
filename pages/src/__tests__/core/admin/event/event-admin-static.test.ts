/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../../../../../..');

const script_dates = readFileSync(
  resolve(repoRoot, 'src/apps/event/static/event/js/event_admin/event_admin.js'),
  'utf8',
);

function loadDates(start: string, end: string) {
  document.body.innerHTML = `<form id="event_form"><input id="id_date" value="${start}"><input id="id_end_date" value="${end}"></form>`;
  window.eval(script_dates);
  return {
    start: document.getElementById('id_date') as HTMLInputElement,
    end: document.getElementById('id_end_date') as HTMLInputElement,
  };
}

describe('event admin end-date auto-fill', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('keeps an end date picked from the calendar (no events fired)', () => {
    const {start, end} = loadDates('2026-12-10', '2026-12-10');
    end.value = '2026-12-12';
    end.focus();
    start.value = '2026-12-11';
    start.dispatchEvent(new Event('input'));
    expect(end.value).toBe('2026-12-12');
  });

  it('still moves the end date with the start when it was not edited', () => {
    const {start, end} = loadDates('2026-12-10', '2026-12-11');
    start.value = '2026-12-20';
    start.dispatchEvent(new Event('input'));
    expect(end.value).toBe('2026-12-21');
  });
});

const script_panels = readFileSync(
  resolve(repoRoot, 'src/apps/event/static/event/js/event_admin/registration_detail_panels.js'),
  'utf8',
);

type Deferred = {resolve: (body: unknown) => void; url: string};

function setup_panels() {
  window.history.pushState({}, '', '/admin/event/eventregistration/add/');
  document.body.innerHTML = `
    <div class="field-row"><div class="field-member"></div></div>
    <select name="member"><option value=""></option><option value="a">A</option><option value="b">B</option></select>`;
  const pending: Deferred[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => new Promise((res) => pending.push({url, resolve: (body) => res({ok: true, json: async () => body})}))),
  );
  window.eval(script_panels);
  window.dispatchEvent(new Event('load'));
  return {pending, select: document.querySelector('select') as HTMLSelectElement};
}

const flush_panels = () => new Promise((r) => setTimeout(r, 0));

describe('registration detail panels', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows the latest selection when responses arrive out of order', async () => {
    const {pending, select} = setup_panels();
    select.value = 'a';
    select.dispatchEvent(new Event('change'));
    select.value = 'b';
    select.dispatchEvent(new Event('change'));
    pending[1].resolve({name: 'Member B'});
    await flush_panels();
    pending[0].resolve({name: 'Member A'});
    await flush_panels();
    const panel = document.getElementById('member-info-panel') as HTMLElement;
    expect(panel.textContent).toContain('Member B');
    expect(panel.textContent).not.toContain('Member A');
  });

  it('stays hidden when cleared before a response arrives', async () => {
    const {pending, select} = setup_panels();
    select.value = 'a';
    select.dispatchEvent(new Event('change'));
    select.value = '';
    select.dispatchEvent(new Event('change'));
    pending[0].resolve({name: 'Member A'});
    await flush_panels();
    expect((document.getElementById('member-info-panel') as HTMLElement).style.display).toBe('none');
  });
});

const checkinDir = resolve(repoRoot, 'src/apps/event/static/event/js/checkin');
const readCheckin = (name: string) => readFileSync(resolve(checkinDir, name), 'utf8');

function setup_checkin() {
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
    window.eval(readCheckin(name));
  }
  document.dispatchEvent(new Event('DOMContentLoaded'));
  return {scans, resolvers};
}

const flush_checkin = () => new Promise((r) => setTimeout(r, 0));

describe('check-in console duplicate submissions', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('sends one scan when a roster Check In button is clicked twice', async () => {
    const {scans, resolvers} = setup_checkin();
    await flush_checkin();
    const button = document.querySelector('[data-roster-list] [data-ticket-code]') as HTMLButtonElement;
    expect(button).toBeTruthy();
    button.click();
    button.click();
    expect(scans.length).toBe(1);
    resolvers[0]();
    await flush_checkin();
    expect(document.querySelector('[data-scan-result]')?.textContent).toContain('Checked in');
  });
});
