import {cleanup, render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {SchedulePage} from '@/routes/events/SchedulePage/page/SchedulePage';
import {schedulePayload} from '@/__tests__/routes/events/SchedulePage/schedule/schedulePageFixtures';

const useCurrentEventScheduleMock = vi.fn();

vi.mock('@/features/events/hooks/useCurrentEventSchedule', () => ({
  useCurrentEventSchedule: (scheduleId?: string | null) => useCurrentEventScheduleMock(scheduleId),
}));

type ScheduleEvent = ReturnType<typeof schedulePayload>['event'];

const renderWithEvent = (event: Partial<ScheduleEvent>) => {
  const data = schedulePayload();
  data.event = {...data.event, ...event};
  useCurrentEventScheduleMock.mockReturnValue({data, loading: false, error: null});
  return render(
    <MemoryRouter initialEntries={['/schedule']}>
      <SchedulePage />
    </MemoryRouter>,
  );
};

describe('SchedulePage event meta line', () => {
  beforeEach(() => {
    useCurrentEventScheduleMock.mockReset();
    // jsdom does not implement scrollIntoView or matchMedia.
    Element.prototype.scrollIntoView = vi.fn();
    delete (window as {matchMedia?: unknown}).matchMedia;
  });

  afterEach(() => {
    cleanup();
  });

  it('formats the ISO date the API sends like the other event pages', () => {
    const {container} = renderWithEvent({date: '2026-05-01', location: 'Conference Center'});
    expect(container.querySelector('.schedule-page-meta')).toHaveTextContent(/^Friday, May 1, 2026 · Conference Center$/);
    expect(screen.queryByText(/2026-05-01/)).not.toBeInTheDocument();
  });

  it('shows only the formatted date when the location is blank', () => {
    const {container} = renderWithEvent({date: '2026-05-01', location: '  '});
    expect(container.querySelector('.schedule-page-meta')).toHaveTextContent(/^Friday, May 1, 2026$/);
  });

  it('shows only the location when the date is blank', () => {
    const {container} = renderWithEvent({date: '', location: 'Conference Center'});
    expect(container.querySelector('.schedule-page-meta')).toHaveTextContent(/^Conference Center$/);
  });

  it('renders no meta line when both are blank', () => {
    const {container} = renderWithEvent({date: '', location: ''});
    expect(container.querySelector('.schedule-page-meta')).toBeNull();
  });
});
