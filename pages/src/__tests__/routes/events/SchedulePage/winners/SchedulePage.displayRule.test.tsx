import {cleanup, render} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import type {EventSchedulePayload} from '@/features/events/api';
import {SchedulePage} from '@/routes/events/SchedulePage/page/SchedulePage';
import {schedulePayload} from '@/__tests__/routes/events/SchedulePage/schedule/schedulePageFixtures';

const useCurrentEventScheduleMock = vi.fn();

vi.mock('@/features/events/hooks/useCurrentEventSchedule', () => ({
  useCurrentEventSchedule: (scheduleId?: string | null) => useCurrentEventScheduleMock(scheduleId),
}));

const GRAND = [{section: 'CSE', winner: 'CSE-417: CADalysts', award: 'TriCal Software Award'}];

/** Payload fields as an API sends them; `winners_display` may hold only some settings (the SPA resolves the rest). */
const settings = (fields: Record<string, unknown>) => fields as unknown as Partial<EventSchedulePayload>;

/** A schedule payload with Show winners on, the grand award above, and a track winner unless `trackWinner` is ''. */
function payload(overrides: Partial<EventSchedulePayload> = {}, trackWinner = 'CSE-101: Team Alpha') {
  const base = schedulePayload();
  base.show_winners = true;
  base.grand_winners = GRAND;
  base.sections[0].tracks[0].winner = trackWinner;
  return {...base, ...overrides};
}

function winnersShown(data: EventSchedulePayload) {
  useCurrentEventScheduleMock.mockReturnValue({data, loading: false, error: null});
  render(
    <MemoryRouter>
      <SchedulePage />
    </MemoryRouter>,
  );
  return document.querySelector('[data-embed-section="schedule-winners"]') !== null;
}

describe('SchedulePage winners display rule', () => {
  beforeEach(() => {
    useCurrentEventScheduleMock.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
    delete (window as {matchMedia?: unknown}).matchMedia;
  });
  afterEach(cleanup);

  it('shows the section when Show winners is on and a part switched on has winners', () => {
    expect(winnersShown(payload())).toBe(true);
  });

  it('shows the grand awards alone when no track has a winner yet', () => {
    expect(winnersShown(payload({}, ''))).toBe(true);
    expect(document.querySelector('.schedule-grand-winners')).not.toBeNull();
    expect(document.querySelector('.schedule-winners')).toBeNull();
  });

  it('hides the section while Show winners is off', () => {
    expect(winnersShown(payload({show_winners: false}))).toBe(false);
  });

  it('hides the section when the parts switched on have no winners', () => {
    const tracksOnly = {winners_display: {version: 1, grand: {show: false, style: 'line'}}};
    expect(winnersShown(payload(settings(tracksOnly), ''))).toBe(false);
    cleanup();
    const grandOnly = {grand_winners: [], winners_display: {version: 1, tracks: {show: false}}};
    expect(winnersShown(payload(settings(grandOnly)))).toBe(false);
  });

  it('shows custom HTML only inside a section that has winners to show', () => {
    const thanks = [{id: 'thanks', position: 'end_of_section', html: '<p>Thanks to our judges</p>', enabled: true}];
    const noWinners = {grand_winners: [], winners_display: {version: 1, custom_html: thanks}};
    expect(winnersShown(payload(settings(noWinners), ''))).toBe(false);
    expect(document.body).not.toHaveTextContent('Thanks to our judges');
    cleanup();

    expect(winnersShown(payload(settings({winners_display: {version: 1, custom_html: thanks}})))).toBe(true);
    expect(document.querySelector('.schedule-winners-custom-block')).toHaveTextContent('Thanks to our judges');
  });

  it('applies the schedule\'s settings', () => {
    const champions = {winners_display: {version: 1, heading: 'Champions', grand: {show: true, style: 'card'}}};

    expect(winnersShown(payload(settings(champions)))).toBe(true);
    expect(document.querySelector('.schedule-winners-title-emphasis')).toHaveTextContent('Champions');
    expect(document.querySelector('.schedule-grand-winner-card.is-cse')).toHaveTextContent('TriCal Software Award');
  });
});
