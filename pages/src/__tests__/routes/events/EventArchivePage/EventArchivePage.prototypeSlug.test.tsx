import {cleanup, render, screen} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, describe, expect, it, vi} from 'vitest';

vi.mock('@/features/projects/hooks/data/usePastProjectsData', () => ({
  usePastProjectsData: () => ({rows: [], loading: false, error: null}),
}));

import {EventArchivePage} from '@/routes/events/EventArchivePage/EventArchivePage';

describe('EventArchivePage inherited slugs', () => {
  afterEach(cleanup);
  it.each(['constructor', '__proto__', 'toString', 'hasOwnProperty'])('/events/%s shows Event Not Found', (slug) => {
    render(
      <MemoryRouter initialEntries={[`/events/${slug}`]}>
        <Routes>
          <Route path="/events/:eventSlug" element={<EventArchivePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByRole('heading', {name: 'Event Not Found'})).toBeTruthy();
  });
});
