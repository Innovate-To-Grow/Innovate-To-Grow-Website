import {act, renderHook} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';

import {useAddToShare} from '@/features/projects/components/shared/search/useAddToShare';
import type {ProjectGridRow} from '@/features/projects/api';

describe('useAddToShare errors', () => {
  it('useAddToShare shows the API reason when the share refuses the rows', async () => {
    const refusal = Object.assign(new Error('Request failed with status code 400'), {
      response: {
        status: 400,
        data: {
          rows: [
            'Your shared curations can hold up to 5,000 projects in all. Remove some projects or delete a curation ' +
              'you no longer need, then save again.',
          ],
        },
      },
    });
    const onAddRows = vi.fn(async () => {
      throw refusal;
    });
    const hydrated: ProjectGridRow = {
      id: '00000000-0000-4000-8000-000000000001',
      semester_label: '2024 Fall',
      class_code: 'CAP',
      team_number: '1',
      team_name: 'Team',
      project_title: 'A project',
      organization: 'Org',
      industry: 'Ag',
      abstract: 'Has an abstract, so no detail request.',
      student_names: 'Ana Example',
      is_presenting: '',
    };
    const {result} = renderHook(() =>
      useAddToShare({currentRows: [], isAlreadyShared: () => false, onAddRows, onMessage: () => {}}),
    );
    let outcome: unknown;
    await act(async () => {
      outcome = await result.current.addSelected([hydrated], {tableId: 't', reportProgress: () => {}});
    });
    expect(JSON.stringify(outcome)).toContain('5,000 projects');
  });
});
