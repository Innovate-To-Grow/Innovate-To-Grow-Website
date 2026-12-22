import {useState} from 'react';
import {act, cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {ProjectGridTable} from '@/features/projects/components/grid/table/ProjectGridTable';
import {useProjectGridTable} from '@/features/projects/components/grid/state/useProjectGridTable';
import {stubGridLayout} from '@/__tests__/features/projects/fixtures/gridLayout';
import {baseProps, makeRows} from '@/__tests__/features/projects/components/grid/table/a11y/a11yFixtures';

// Copy Project Link is confirmed through the table's one live region, which is always in the page: a status
// element that only appears with its message is often not read out, and one per row would fill the table with
// empty live regions.

/** A past-projects table with every row open, so each row shows Copy Project Link. */
const OpenGrid = () => {
  const [items] = useState(() => makeRows(2));
  const table = useProjectGridTable({rows: items, defaultSortField: 'semester_label'});
  return (
    <ProjectGridTable
      {...baseProps}
      linkScope="past"
      rows={items}
      pagedRows={table.pagedRows}
      filteredCount={items.length}
      totalCount={items.length}
      expandedKeys={new Set(items.map((item) => item.__key))}
      onToggleExpanded={table.toggleExpanded}
      onToggleAllDetails={table.toggleAllDetails}
      allDetailsExpanded
    />
  );
};

const liveRegion = (container: HTMLElement) =>
  container.querySelector('.project-grid-table-shell > p[aria-live="polite"]') as HTMLElement;

const setClipboard = (writeText: unknown) =>
  Object.defineProperty(window.navigator, 'clipboard', {value: writeText, configurable: true});

describe('ProjectGridTable copy-link announcements', () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    setClipboard(undefined);
  });

  it('announces a copied link in the table live region and adds no per-row status', async () => {
    stubGridLayout('desktop');
    setClipboard({writeText: vi.fn().mockResolvedValue(undefined)});
    const {container} = render(<OpenGrid />);
    const region = liveRegion(container);
    expect(region).toHaveTextContent('');

    const [first] = screen.getAllByRole('button', {name: /^Copy Project Link for /});
    await act(async () => {
      fireEvent.click(first);
    });

    expect(region).toHaveTextContent('Project link copied.');
    // Still shown beside the button for sighted users, but not as a second live region.
    expect(screen.getByText('Project link copied.', {selector: '.project-grid-copy-status'})).toBeVisible();
    expect(screen.queryAllByRole('status')).toHaveLength(0);
  });

  it('changes the live region text on a repeated copy, so the same message is read out again', async () => {
    stubGridLayout('desktop');
    setClipboard({writeText: vi.fn().mockResolvedValue(undefined)});
    const {container} = render(<OpenGrid />);
    const region = liveRegion(container);
    const [first, second] = screen.getAllByRole('button', {name: /^Copy Project Link for /});

    await act(async () => {
      fireEvent.click(first);
    });
    const firstText = region.textContent;
    await act(async () => {
      fireEvent.click(second);
    });

    expect(region).toHaveTextContent('Project link copied.');
    expect(region.textContent).not.toBe(firstText);
  });

  it('announces a failed copy in the same live region', async () => {
    stubGridLayout('desktop');
    setClipboard({writeText: vi.fn().mockRejectedValue(new Error('denied'))});
    const execCommand = vi.fn().mockReturnValue(false);
    Object.defineProperty(document, 'execCommand', {value: execCommand, configurable: true});
    const {container} = render(<OpenGrid />);

    const [first] = screen.getAllByRole('button', {name: /^Copy Project Link for /});
    await act(async () => {
      fireEvent.click(first);
    });

    expect(liveRegion(container)).toHaveTextContent('Could not copy the link.');
    expect(screen.queryAllByRole('status')).toHaveLength(0);
  });
});
