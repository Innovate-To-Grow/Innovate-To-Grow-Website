import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, useLocation} from 'react-router';
import {afterEach, describe, expect, it, vi} from 'vitest';

const fetchNews = vi.hoisted(() => vi.fn());
vi.mock('@/features/news', () => ({fetchNews: (page: number) => fetchNews(page)}));

import {NewsPage} from '@/routes/news/NewsPage/NewsPage';

const Loc = () => <span data-testid="loc">{useLocation().search}</span>;
const article = (id: string) => ({id, title: `Story ${id}`, summary: '', image_url: '', published_at: '2026-01-01T00:00:00Z'});

describe('NewsPage page in the URL', () => {
  afterEach(() => {
    cleanup();
    fetchNews.mockReset();
  });

  it('loads the page from ?page= and writes page changes to the URL, then focuses the heading', async () => {
    fetchNews.mockImplementation(async (page: number) => ({
      count: 36,
      next: page < 3 ? 'n' : null,
      previous: page > 1 ? 'p' : null,
      results: [article(`a${page}`)],
    }));
    render(
      <MemoryRouter initialEntries={['/news?page=3']}>
        <NewsPage />
        <Loc />
      </MemoryRouter>,
    );
    await screen.findByText('Story a3');
    expect(fetchNews).toHaveBeenCalledWith(3);

    fireEvent.click(screen.getByRole('button', {name: 'Page 2'}));
    await screen.findByText('Story a2');
    expect(screen.getByTestId('loc').textContent).toBe('?page=2');
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('heading', {name: 'News'})));
  });
});
