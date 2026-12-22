import {cleanup, render, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {PastProjectsBuilder} from '@/features/projects/components/curation/builder/composition/PastProjectsBuilder';
import type {ProjectGridRow} from '@/features/projects/components/grid/contracts/projectGrid';
import {
  DRAFT_STORAGE_KEY,
  ID_ALPHA,
  ID_BRAVO,
  ROWS,
  signedOut,
} from '@/__tests__/features/projects/components/curation/builder/composition/catalog/pastProjectsBuilderHandoverFixtures';

const mockUseAuth = vi.fn();
const mockHydrate = vi.fn();

vi.mock('@/features/auth', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/auth')>();
  return {...actual, useAuth: () => mockUseAuth()};
});

vi.mock('@/features/projects/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/projects/api')>();
  return {...actual, hydrateProjectGridRowsSettled: (...args: unknown[]) => mockHydrate(...args)};
});

const renderBuilder = () => (
  <PastProjectsBuilder rows={ROWS} loading={false} error={null} onCreateShare={vi.fn()} />
);

describe('widget handover whose details fail to load', () => {
  beforeEach(() => {
    mockUseAuth.mockReset().mockReturnValue(signedOut);
    // The detail requests fail (API down / network): every row is reported failed.
    mockHydrate.mockReset().mockImplementation(async (rows: ProjectGridRow[]) => ({
      rows,
      failedIndexes: rows.map((_, index) => index),
      unavailableIndexes: [],
    }));
    localStorage.clear();
    sessionStorage.clear();
  });
  afterEach(() => {
    cleanup();
    window.history.replaceState(null, '', '/');
  });

  it('empty draft: the failure is reported', async () => {
    window.history.replaceState({idx: 0}, '', `/past-projects#curation-draft=${ID_ALPHA},${ID_BRAVO}`);
    render(renderBuilder());
    await waitFor(() => expect(mockHydrate).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe(''));
    // Let the promise chain settle.
    await new Promise((resolve) => setTimeout(resolve, 50));
    const text = document.body.textContent ?? '';
    expect(/could not be loaded/i.test(text)).toBe(true);
    expect(text).not.toMatch(/still selected/);
  });

  it('existing draft: the failure does not claim the rows are still selected', async () => {
    localStorage.setItem(
      DRAFT_STORAGE_KEY,
      JSON.stringify({owner: null, rows: [{...ROWS[0], id: '44444444-4444-4444-8444-444444444444', project_title: 'Kept', abstract: 'x'}], name: '', note: ''}),
    );
    window.history.replaceState({idx: 0}, '', `/past-projects#curation-draft=${ID_ALPHA},${ID_BRAVO}`);
    render(renderBuilder());
    await waitFor(() => expect(mockHydrate).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(document.body.textContent).toMatch(/could not be loaded/));
    expect(document.body.textContent).not.toMatch(/still selected/);
  });
});
