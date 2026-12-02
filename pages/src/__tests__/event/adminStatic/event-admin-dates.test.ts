/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {beforeEach, describe, expect, it} from 'vitest';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../../../../..');
const script = readFileSync(
  resolve(repoRoot, 'src/apps/event/static/event/js/event_admin/event_admin.js'),
  'utf8',
);

function load(start: string, end: string) {
  document.body.innerHTML = `<form id="event_form"><input id="id_date" value="${start}"><input id="id_end_date" value="${end}"></form>`;
  window.eval(script);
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
    const {start, end} = load('2026-12-10', '2026-12-10');
    end.value = '2026-12-12';
    end.focus();
    start.value = '2026-12-11';
    start.dispatchEvent(new Event('input'));
    expect(end.value).toBe('2026-12-12');
  });

  it('still moves the end date with the start when it was not edited', () => {
    const {start, end} = load('2026-12-10', '2026-12-11');
    start.value = '2026-12-20';
    start.dispatchEvent(new Event('input'));
    expect(end.value).toBe('2026-12-21');
  });
});
