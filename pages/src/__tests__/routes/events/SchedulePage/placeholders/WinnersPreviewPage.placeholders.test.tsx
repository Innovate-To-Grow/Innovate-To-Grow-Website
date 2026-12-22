import {act, cleanup, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import type {EventSchedulePayload} from '@/features/events/api';
import {SchedulePage} from '@/routes/events/SchedulePage/page/SchedulePage';
import {WinnersPreviewPage} from '@/routes/events/SchedulePage/winners/WinnersPreviewPage';
import {schedulePayload} from '../schedule/schedulePageFixtures';
import {winnerSections, winnersData} from '../winners/winnersFixtures';

/**
 * Synced info in the admin's preview (/_winners-preview): filled in exactly as on the public schedule page, and a
 * warning, for the admin only, that lists what matches nothing.
 */
const useCurrentEventScheduleMock = vi.fn();

vi.mock('@/features/events/hooks/useCurrentEventSchedule', () => ({
  useCurrentEventSchedule: (scheduleId?: string | null) => useCurrentEventScheduleMock(scheduleId),
}));

const NONCE = 'placeholders-nonce';
const WARNING = '[data-preview-warning="unmatched-placeholders"]';
const block = (id: string, position: string, html: string) => ({id, position, html, enabled: true});
const FIXTURE = {...winnersData(), sections: winnerSections().map((section, index) => ({...section, display_order: index}))};

/** Opens the preview and posts it `payload`, as the admin page does. */
async function preview(payload: Record<string, unknown>, seq = 1) {
  if (seq === 1) {
    window.history.replaceState({}, '', `/_winners-preview?nonce=${NONCE}`);
    Object.defineProperty(window, 'parent', {configurable: true, value: {postMessage: vi.fn()}});
    render(<WinnersPreviewPage />);
  }
  const data = {type: 'schedule-winners-preview', nonce: NONCE, seq, payload, context: {}};
  act(() => {
    window.dispatchEvent(new MessageEvent('message', {origin: window.location.origin, source: window.parent, data}));
  });
  await screen.findAllByText(/Once Upon a Spine/);
}

const withBlocks = (blocks: unknown[], base: object = FIXTURE) => ({...base, winners_display: {version: 1, custom_html: blocks}});
const blockHtml = () => [...document.querySelectorAll('.schedule-winners-custom-block')].map((node) => node.innerHTML);

// Every kind of synced info, in text and in an attribute, and one word that matches nothing.
const BLOCKS = [
  block('top', 'before_heading', '<p class="lead" title="{{award 1}}">{{event_name}}: {{heading}} {{winner 1}} / {{winner 2 name}}</p>'),
  block('end', 'end_of_section', '<p>{{track winner 1}} ({{track 1}}, {{track 1 topic}}), {{track winner 2}} ({{track 2}}){{winner 9}}</p>'),
];

/** A public schedule whose classes come out of order: the page shows CAP before CSE. */
function publicPayload(): EventSchedulePayload {
  const base = schedulePayload();
  const cse = base.sections[0];
  cse.tracks[0].winner = 'CSE-101: Team Alpha';
  const capTrack = {...cse.tracks[1], id: 'track-cap-4', track_number: 4, topic: 'Bridges', winner: 'CAP-404: Bridge Builders', slots: []};
  const cap = {...cse, id: 'section-cap', code: 'CAP', label: 'Capstone', display_order: 2, tracks: [capTrack]};
  return {
    ...base,
    show_winners: true,
    grand_winners: [
      {section: 'CSE', winner: 'CSE-417: CADalysts', award: ''},
      {section: 'CAP', winner: 'CAP-202: Once Upon a Spine', award: 'TriCal Engineering Award'},
    ],
    sections: [cse, cap],
    winners_display: {version: 1, custom_html: BLOCKS} as unknown as EventSchedulePayload['winners_display'],
  };
}

describe('WinnersPreviewPage synced info', () => {
  beforeEach(() => {
    useCurrentEventScheduleMock.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
    delete (window as {matchMedia?: unknown}).matchMedia;
  });

  afterEach(() => {
    cleanup();
    Object.defineProperty(window, 'parent', {configurable: true, value: window});
    window.history.replaceState({}, '', '/');
  });

  it('warns about synced info that matches nothing: each word once, in page order', async () => {
    await preview(withBlocks([
      block('end', 'end_of_section', '<p>{{winner 9}} and {{award 1}}</p>'),
      block('top', 'before_heading', '<p>{{Evnt name}}{{winner 9}}</p>'),
      {...block('off', 'after_heading', '<p>{{switched off}}</p>'), enabled: false},
    ]));

    const warning = document.querySelector(WARNING) as HTMLElement;
    expect(warning).toHaveTextContent('Some synced info in your custom HTML matches nothing');
    expect(warning).toHaveTextContent('{{Evnt name}}, {{winner 9}}');
    expect(warning).not.toHaveTextContent('switched off');
    expect(screen.getByText(/and TriCal Engineering Award/)).toBeInTheDocument();
  });

  it('drops the warning once every word matches, and shows none when all match', async () => {
    await preview(withBlocks([block('end', 'end_of_section', '<p>{{winer 1}}</p>')]));
    expect(document.querySelector(WARNING)).not.toBeNull();

    await preview(withBlocks([block('end', 'end_of_section', '<p>{{winner 1}}</p>')]), 2);

    await waitFor(() => expect(document.querySelector(WARNING)).toBeNull());
    expect(document.querySelector('.schedule-winners-custom-block')).toHaveTextContent('CAP-202: Once Upon a Spine');
  });

  it('fills the blocks exactly as the public schedule page does', async () => {
    const data = publicPayload();
    useCurrentEventScheduleMock.mockReturnValue({data, loading: false, error: null});
    render(<MemoryRouter><SchedulePage /></MemoryRouter>);
    const publicBlocks = blockHtml();
    expect(document.querySelector(WARNING)).toBeNull();
    cleanup();

    const {event, show_winners, grand_winners, sections, winners_display} = data;
    await preview({event, show_winners, grand_winners, sections, winners_display});

    expect(blockHtml()).toEqual(publicBlocks);
    expect(publicBlocks).toEqual([
      '<p class="lead" title="Software Award">Demo Day: Winners! CSE-417: CADalysts / Once Upon a Spine</p>',
      '<p>CAP-404: Bridge Builders (Track 4, Bridges), CSE-101: Team Alpha (Track 1)</p>',
    ]);
    expect(document.querySelector(WARNING)).toHaveTextContent('{{winner 9}}');
  });
});
