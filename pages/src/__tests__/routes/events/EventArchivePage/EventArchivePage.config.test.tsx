import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {Link, MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {EventArchivePage} from '@/routes/events/EventArchivePage/EventArchivePage';
import {archive} from './archiveFixture';

const mocks = vi.hoisted(() => ({fetch: vi.fn(), projects: vi.fn()}));
vi.mock('@/features/cms/api', () => ({fetchEventArchive: mocks.fetch}));
vi.mock('@/features/projects/hooks/data/usePastProjectsData', () => ({usePastProjectsData: mocks.projects}));
vi.mock('@/components/SheetsDataTable', () => ({SheetsDataTable: () => <div>Project rows</div>}));

function visit() {
  render(
    <MemoryRouter initialEntries={['/events/2031-spring']}>
      <Link to="/events/2031-fall">Next term</Link>
      <Routes><Route path="/events/:eventSlug" element={<EventArchivePage />} /></Routes>
    </MemoryRouter>,
  );
}

const spring = {...archive, year: 2031, season: 1, title: 'Spring showcase'};

describe('CMS-driven event archive', () => {
  beforeEach(() => {
    mocks.fetch.mockReset();
    mocks.projects.mockReset().mockReturnValue({rows: [], loading: false, error: null});
  });
  afterEach(cleanup);

  it('renders new terms and class layouts without a bundled event list', async () => {
    mocks.fetch.mockResolvedValue(spring);
    visit();
    expect(await screen.findByRole('heading', {name: spring.title})).toBeVisible();
    expect(screen.getByText('Talks')).toBeVisible();
    expect(screen.getByText('Team directory')).toBeVisible();
    expect(screen.getByText('Engineering Capstone (CAP)')).toBeVisible();
    expect(screen.getByText('FoodTech')).toBeVisible();
    expect(screen.getByText('3:30')).toBeVisible();
    expect(mocks.projects).toHaveBeenCalledWith({year: 2031, season: 1});
  });

  it('never loads projects for an unpublished term', async () => {
    mocks.fetch.mockRejectedValue({response: {status: 404}});
    visit();
    expect(await screen.findByRole('heading', {name: 'Event Not Found'})).toBeVisible();
    expect(mocks.projects).not.toHaveBeenCalled();
  });

  it('offers retry on network failure and supports project-only archives', async () => {
    mocks.fetch.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({...spring, classes: []});
    visit();
    fireEvent.click(await screen.findByRole('button', {name: 'Try again'}));
    expect(await screen.findByText('Project rows')).toBeVisible();
    expect(screen.queryByText('Talks')).toBeNull();
  });

  it('aborts the previous layout request on navigation', async () => {
    mocks.fetch.mockReturnValueOnce(new Promise(() => {})).mockResolvedValue({...spring, season: 2, title: 'Fall'});
    visit();
    const signal = mocks.fetch.mock.calls[0][1];
    fireEvent.click(screen.getByText('Next term'));
    expect(await screen.findByRole('heading', {name: 'Fall'})).toBeVisible();
    expect(signal.aborted).toBe(true);
    expect(mocks.projects).toHaveBeenCalledWith({year: 2031, season: 2});
  });
});
