import {act, cleanup, render, screen, within} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {MyCurationsPanel} from '@/features/projects/components/curation/myCurations/MyCurationsPanel';
import type {PastProjectShareSummary} from '@/features/projects/api';

const mockUseAuth = vi.fn();
const mockListMyShares = vi.fn();

vi.mock('@/features/auth', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/auth')>();
  return {
    ...actual,
    useAuth: () => mockUseAuth(),
  };
});

vi.mock('@/features/projects/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/projects/api')>();
  return {
    ...actual,
    listMyShares: () => mockListMyShares(),
  };
});

const member = (memberUuid: string) => ({
  isAuthenticated: true,
  isInitializing: false,
  user: {member_uuid: memberUuid, email: `${memberUuid}@example.com`},
});

const share = (overrides: Partial<PastProjectShareSummary>): PastProjectShareSummary => ({
  id: 'share-1',
  name: 'Water projects',
  note: '',
  version: 1,
  share_url: 'https://i2g.example/past-projects/share-1',
  row_count: 3,
  created_at: '2026-09-01T10:00:00Z',
  updated_at: '2026-09-01T10:00:00Z',
  ...overrides,
});

const renderPanel = async () => {
  const view = render(
    <MemoryRouter>
      <MyCurationsPanel />
    </MemoryRouter>,
  );
  await act(async () => {});
  return view;
};

describe('MyCurationsPanel status and dates', () => {
  beforeEach(() => {
    mockUseAuth.mockReset().mockReturnValue(member('member-1'));
    mockListMyShares.mockReset();
  });
  afterEach(() => cleanup());

  it('says saved for a never-edited curation and updated for an edited one', async () => {
    mockListMyShares.mockResolvedValue([
      share({id: 'a', name: 'Fresh', updated_at: '2026-09-01T10:00:00.050Z'}),
      share({id: 'b', name: 'Edited', updated_at: '2026-09-03T10:00:00Z', version: 2}),
    ]);
    await renderPanel();
    const item = (name: string) => screen.getByText(name).closest('li') as HTMLElement;
    expect(within(item('Fresh')).getByText(/saved/)).toBeTruthy();
    expect(within(item('Edited')).getByText(/updated/)).toBeTruthy();
  });

  it('keeps the live region rendered (not display: none) before any copy', async () => {
    mockListMyShares.mockResolvedValue([share({})]);
    await renderPanel();
    const status = screen.getByRole('status');
    expect(status.textContent).toBe('');
    expect(status.className).toContain('past-projects-my-curations-status');
  });
});
