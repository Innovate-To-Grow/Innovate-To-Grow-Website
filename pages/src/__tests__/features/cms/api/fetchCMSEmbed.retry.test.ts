import {beforeEach, describe, expect, it, vi} from 'vitest';

const get = vi.hoisted(() => vi.fn());
vi.mock('@/lib/api', () => ({api: {get}}));

import {fetchCMSEmbed} from '@/features/cms/api';

describe('fetchCMSEmbed retry', () => {
  beforeEach(() => get.mockReset());

  it('retries once after a 502 and resolves', async () => {
    get.mockRejectedValueOnce({response: {status: 502, headers: {'retry-after': '0'}}});
    get.mockResolvedValueOnce({data: {slug: 'x'}});
    await expect(fetchCMSEmbed('x')).resolves.toEqual({slug: 'x'});
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('does not retry a 404', async () => {
    get.mockRejectedValueOnce({response: {status: 404}});
    await expect(fetchCMSEmbed('x')).rejects.toBeTruthy();
    expect(get).toHaveBeenCalledTimes(1);
  });
});
