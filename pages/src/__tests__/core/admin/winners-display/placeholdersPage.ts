// The Winners display page with synced info and examples to offer: the fixtures and finders of
// winners-display-{placeholders,examples}-static.test.ts (winners_display_placeholders.js).

import type {vi} from 'vitest';

import {jsonResponse} from '../../adminStatic';
import {SAVED, jsonScript, start} from '../event/winnersDisplayPage';

export const LONG = 'CSE-420: No Edge Left Behind, controlled benchmark comparing genealogy reconstruction methods';
const entry = (token: string, label: string, value: string) => ({token, label, about: `What ${token} shows`, value});
export const GROUPS = [
  {kind: 'event', title: 'This event', entries: [entry('{{event_name}}', 'Event name', 'Fall'), entry('{{heading}}', 'Heading', 'Winners!')]},
  {kind: 'grand', title: 'Grand award 1 (CAP)', entries: [
    entry('{{winner 1}}', 'Winner 1', 'CAP-202: Once Upon a Spine'),
    entry('{{winner 1 name}}', "Winner 1's project", 'Once Upon a Spine'),
    entry('{{award 1}}', 'Award 1', 'TriCal Engineering Award'),
  ]},
  {kind: 'track', title: 'Track winner 1 (CSE)', entries: [
    entry('{{track winner 1}}', 'Track winner 1', LONG),
    entry('{{track 1}}', "Track winner 1's track", 'Track 5'),
    entry('{{track 1 topic}}', "Track winner 1's topic", ''),
  ]},
];
export const EXAMPLES = [
  {key: 'banner', label: 'Big congratulations banner', html: '<div class="schedule-winners-custom-banner">\n  <h2>{{winner 1}}</h2>\n</div>\n'},
  {key: 'thanks', label: 'Sponsor thank-you line', html: '<p class="schedule-winners-custom-center">Thank you!</p>\n'},
];
/** The page with a saved block, the synced info and the examples, and its table's one row: {{heading}}. */
const VARS = {
  saved_preview: jsonScript('winners-display-saved', {...SAVED, placeholders: GROUPS}),
  custom_html_examples: jsonScript('winners-custom-html-examples', EXAMPLES),
  'group.title': 'This event',
  'item.token': '{{heading}}',
  'item.value': 'Winners!',
};

export const open = (options: Parameters<typeof start>[0] = {}) => start({savedBlock: true, vars: VARS, ...options});

/** The preview's frame ready, and every preview request answered with `placeholders`. */
export function answering(fetchMock: ReturnType<typeof vi.fn>, frame: ReturnType<typeof start>, placeholders?: unknown) {
  frame.fromFrame({type: 'schedule-winners-preview-ready'});
  frame.ackLatest();
  fetchMock.mockResolvedValue(jsonResponse(200, {payload: {}, notes: [], placeholders}));
}

export const rows = () => [...document.querySelectorAll<HTMLElement>('[data-custom-html-list] > [data-custom-html-row]')];
export const code = (row: HTMLElement) => row.querySelector('textarea') as HTMLTextAreaElement;
export const chips = (row: HTMLElement) => [...row.querySelectorAll<HTMLButtonElement>('[data-placeholder-token]')];
export const chip = (row: HTMLElement, token: string) =>
  row.querySelector(`[data-placeholder-token="${token}"]`) as HTMLButtonElement;
export const example = (row: HTMLElement, key: string) =>
  row.querySelector(`[data-custom-html-example="${key}"]`) as HTMLButtonElement;
/** The table's value of {{heading}} now. */
export const now = () => document.querySelector('[data-placeholder-now="{{heading}}"]')?.textContent;
