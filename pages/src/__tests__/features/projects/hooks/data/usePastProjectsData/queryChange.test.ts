import {act, renderHook, waitFor} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';

const archive = vi.hoisted(() => ({
  fetchAllPastProjectArchive: vi.fn(),
}));

vi.mock('@/features/projects/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/projects/api')>()),
  fetchAllPastProjectArchive: archive.fetchAllPastProjectArchive,
}));

import {usePastProjectsData} from '@/features/projects/hooks/data/usePastProjectsData';

const compact = (label: string, title: string) => ({
  id: `00000000-0000-4000-8000-00000000000${title.length % 10}`,
  semester_label: label,
  class_code: 'CAP',
  team_number: '1',
  team_name: 'Team',
  project_title: title,
  organization: 'Org',
  industry: 'Ag',
  student_names: 'Ana Example',
  track: null,
  presentation_order: null,
});

describe('past projects hooks regressions', () => {
  it('usePastProjectsData reports loading for a new year/season', async () => {
    let resolveSecond: (rows: unknown[]) => void = () => {};
    archive.fetchAllPastProjectArchive
      .mockResolvedValueOnce([compact('2024-2 Fall', 'Fall 2024 project')])
      .mockImplementationOnce(() => new Promise((resolve) => (resolveSecond = resolve)));
    const {result, rerender} = renderHook(({query}) => usePastProjectsData(query), {
      initialProps: {query: {year: 2024, season: 2 as 1 | 2}},
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    rerender({query: {year: 2025, season: 1 as 1 | 2}});
    const pendingState = {loading: result.current.loading, rows: result.current.rows.map((row) => row['Year-Semester'])};
    await act(async () => resolveSecond([compact('2025-1 Spring', 'Spring 2025 project')]));
    expect(result.current.rows.map((row) => row['Year-Semester'])).toEqual(['2025 Spring']);
    expect(pendingState).toEqual({loading: true, rows: []});
  });

});
