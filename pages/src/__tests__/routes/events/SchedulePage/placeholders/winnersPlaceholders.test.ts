import {describe, expect, it} from 'vitest';

import {
  escapeHtml,
  fillPlaceholders,
  placeholderKey,
  placeholderValues,
  projectName,
} from '@/routes/events/SchedulePage/winners/winnersPlaceholders';
import type {WinnersData} from '@/routes/events/SchedulePage/winners/winnersModel';
import {display, winnerSections, winnersData} from '../winners/winnersFixtures';

/**
 * Synced info in custom HTML (winnersPlaceholders.ts): each word's value from the fixtures' winners, the same example
 * src/apps/event/tests/services/schedule_display/test_placeholders.py pins for the admin's list.
 */
const values = (raw: Record<string, unknown> = {}, data: WinnersData = winnersData()) =>
  placeholderValues(data, winnerSections(), display(raw));
const fill = (html: string, raw: Record<string, unknown> = {}) => fillPlaceholders(html, values(raw));

describe('placeholderValues', () => {
  it('gives the event, each grand award in order and each track winner class by class', () => {
    expect(Object.fromEntries(values())).toEqual({
      eventname: '2026 Fall I2G Event',
      heading: 'Winners!',
      winner1: 'CAP-202: Once Upon a Spine',
      winner1name: 'Once Upon a Spine',
      award1: 'TriCal Engineering Award',
      winner2: 'CSE-417: CADalysts',
      winner2name: 'CADalysts',
      award2: 'Software Award',
      winner3: 'XYZ-1: Elsewhere',
      winner3name: 'Elsewhere',
      award3: 'Grand Award',
      trackwinner1: 'CAP-203: Power Aspire',
      track1: 'Track 1',
      track1topic: 'Mechanics',
      trackwinner2: 'CAP-208: Boll Busters',
      track2: 'Track 3',
      track2topic: 'Farming',
      trackwinner3: 'CSE-420: No Edge Left Behind',
      track3: 'Track 5',
      track3topic: 'Tools',
    });
  });

  it('follows the settings being edited: the heading and a typed award label', () => {
    const edited = values({heading: 'Champions', award_labels: {CSE: 'Software Prize'}});

    expect([edited.get('heading'), edited.get('award1'), edited.get('award2')]).toEqual([
      'Champions',
      'TriCal Engineering Award',
      'Software Prize',
    ]);
  });

  it('keeps the winners of a hidden part, and has only the event without grand winners or tracks', () => {
    expect(values({grand: {show: false}, tracks: {show: false}}).get('trackwinner3')).toBe('CSE-420: No Edge Left Behind');

    const bare = {...winnersData(), grand_winners: undefined} as unknown as WinnersData;
    expect([...placeholderValues(bare, [], display()).keys()]).toEqual(['eventname', 'heading']);
  });
});

describe('projectName', () => {
  it.each([
    ['CAP-202: Once Upon a Spine', 'Once Upon a Spine'],
    ['  CSE-417 :  CADalysts  ', 'CADalysts'],
    ['CAP-202: Part one: the sequel', 'Part one: the sequel'],
    ['Team Rocket: Launch', 'Team Rocket: Launch'],
    ['Alpha: Launch', 'Alpha: Launch'],
    ['CAP-202:   ', 'CAP-202:   '],
    ['CAP-202 Once Upon a Spine', 'CAP-202 Once Upon a Spine'],
    ['', ''],
  ])('reads %j as %j', (winner, name) => {
    expect(projectName(winner)).toBe(name);
  });

  it('stays quick on a long winner that does not start with a team number', () => {
    const long = `${' '.repeat(50_000)}${'a1'.repeat(50_000)} b`;
    const started = performance.now();

    expect(projectName(long)).toBe(long);
    expect(performance.now() - started).toBeLessThan(1000);
  });
});

describe('placeholderKey', () => {
  it.each(['winner 1', 'Winner 1', 'WINNER_1', 'winner1', ' winner-01 ', 'winner\t1'])('reads %j as winner1', (word) => {
    expect(placeholderKey(word)).toBe('winner1');
  });
});

describe('fillPlaceholders', () => {
  it('fills every kind of synced info', () => {
    const html =
      '{{event_name}} | {{heading}} | {{winner 2}} | {{winner 1 name}} | {{award 3}} | ' +
      '{{track winner 2}} | {{track 2}} | {{track 2 topic}}';

    expect(fill(html)).toEqual({
      html:
        '2026 Fall I2G Event | Winners! | CSE-417: CADalysts | Once Upon a Spine | Grand Award | ' +
        'CAP-208: Boll Busters | Track 3 | Farming',
      unmatched: [],
    });
  });

  it('reads capitals, spaces, underscores, hyphens and leading zeros alike', () => {
    const words = ['{{Winner 1}}', '{{winner_1}}', '{{winner1}}', '{{ WINNER-01 }}'];

    expect(fill(words.join('/')).html).toBe(words.map(() => 'CAP-202: Once Upon a Spine').join('/'));
    expect(fill('{{Event Name}}/{{TRACK_WINNER_1}}/{{Track 1 Topic}}').html).toBe(
      '2026 Fall I2G Event/CAP-203: Power Aspire/Mechanics',
    );
  });

  it('escapes each value, so it stays text even inside a quoted attribute', () => {
    const name = `<img src=x onerror="alert(1)"> & 'quotes' $& $1`;
    const data = winnersData({event: {id: 'schedule-fall', name}});
    const escaped = '&lt;img src=x onerror=&quot;alert(1)&quot;&gt; &amp; &#39;quotes&#39; $&amp; $1';

    expect(escapeHtml(name)).toBe(escaped);
    expect(fillPlaceholders('<p title="{{event_name}}">{{event_name}}</p>', values({}, data)).html).toBe(
      `<p title="${escaped}">${escaped}</p>`,
    );
  });

  it('fills in once: a value that looks like synced info stays as it is', () => {
    const data = winnersData({event: {id: 'schedule-fall', name: '{{heading}}'}});

    expect(fillPlaceholders('{{event_name}} {{heading}}', values({}, data)).html).toBe('{{heading}} Winners!');
  });

  it('leaves out what matches nothing and lists it as typed, in order', () => {
    const {html, unmatched} = fill('<p>{{winner 4}}|{{track winner 9}}|{{winnr 1}}|{{winner 1}}|{{winner 4}}</p>');

    expect(html).toBe('<p>|||CAP-202: Once Upon a Spine|</p>');
    expect(unmatched).toEqual(['{{winner 4}}', '{{track winner 9}}', '{{winnr 1}}', '{{winner 4}}']);
  });

  it('leaves alone what is not synced info', () => {
    const text = `{single} {{}} {{<b>winner 1</b>}} {{"winner 1"}} {{${'x'.repeat(61)}}} {{winner 1}`;

    expect(fill(text)).toEqual({html: text, unmatched: []});
  });
});
