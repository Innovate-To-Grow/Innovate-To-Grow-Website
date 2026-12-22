import {act, renderHook} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';

import {useSharedListEditor} from '@/features/projects/components/curation/merged/shared/useSharedListEditor';
import {
  createProjectGridItems,
  stripProjectGridItem,
  type ProjectGridRow,
} from '@/features/projects/components/grid/contracts/projectGrid';

const row = (id: string, title: string): ProjectGridRow => ({
  id,
  semester_label: '2024 Fall',
  class_code: 'CAP',
  team_number: id.slice(0, 2),
  team_name: `${title} team`,
  project_title: title,
  organization: 'Example Org',
  industry: 'Tech',
  abstract: `${title} abstract`,
  student_names: 'A Student',
  is_presenting: '',
  catalog: 'archive',
});

const A = row('11111111-1111-4111-8111-111111111111', 'Alpha');
const R = row('22222222-2222-4222-8222-222222222222', 'Removed');
const C = row('33333333-3333-4333-8333-333333333333', 'Charlie');
const P1 = row('44444444-4444-4444-8444-444444444444', 'Added One');
const P2 = row('55555555-5555-4555-8555-555555555555', 'Added Two');

describe('useSharedListEditor undo', () => {
  it('re-inserts the removed row into the current rows and keeps rows added since', async () => {
    const onUpdateShare = vi.fn().mockResolvedValue(undefined);
    const propsFor = (rows: ProjectGridRow[]) => {
      const items = createProjectGridItems(rows, 'shared-x');
      return {rows: items, allRows: items.map(stripProjectGridItem), title: 'My list', note: '', onUpdateShare, onStatus: vi.fn()};
    };
    const {result, rerender} = renderHook((props) => useSharedListEditor(props), {initialProps: propsFor([A, R, C])});
    await act(async () => {
      await result.current.deleteRow(createProjectGridItems([A, R, C], 'shared-x')[1]);
    });
    rerender(propsFor([A, C]));
    rerender(propsFor([A, C, P1, P2]));
    await act(async () => {
      await result.current.undoRows();
    });
    const submitted = onUpdateShare.mock.calls.at(-1)?.[0] as ProjectGridRow[];
    expect(submitted.map((r) => r.project_title)).toEqual(['Alpha', 'Removed', 'Charlie', 'Added One', 'Added Two']);
  });
});
