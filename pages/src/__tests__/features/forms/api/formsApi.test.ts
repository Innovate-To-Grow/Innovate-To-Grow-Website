import {afterEach, describe, expect, it, vi} from 'vitest';
import {
  deleteDraft,
  fetchDraft,
  fetchFormDefinition,
  fetchFormMemberContext,
  fetchOwnResponse,
  formPath,
  saveDraft,
  submitFormResponse,
  updateOwnResponse,
} from '@/features/forms/api';

const http = vi.hoisted(() => ({
  get: vi.fn(),
  authGet: vi.fn(),
  authPost: vi.fn(),
  authPut: vi.fn(),
  authDelete: vi.fn(),
}));
vi.mock('@/lib/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api')>()),
  api: {get: http.get},
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  authApi: {get: http.authGet, post: http.authPost, put: http.authPut, delete: http.authDelete},
}));

describe('dynamic forms API', () => {
  afterEach(() => {
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  it('builds encoded form paths', () => {
    expect(formPath('a b')).toBe('/dynamic-forms/a%20b/');
    expect(formPath('x', 'me/')).toBe('/dynamic-forms/x/me/');
  });

  it('fetches the public definition anonymously, fresh when asked', async () => {
    vi.useFakeTimers({now: 1234});
    const signal = new AbortController().signal;
    http.get.mockResolvedValue({data: {title: 'T'}});
    expect(await fetchFormDefinition('feedback', signal)).toEqual({title: 'T'});
    expect(http.get).toHaveBeenLastCalledWith('/dynamic-forms/feedback/', {signal});
    await fetchFormDefinition('feedback', undefined, {fresh: true});
    expect(http.get).toHaveBeenLastCalledWith('/dynamic-forms/feedback/', {signal: undefined, params: {fresh: 1234}});
  });

  it('fetches the member context with a fresh identity', async () => {
    http.authGet.mockResolvedValue({data: {profile: {}}});
    expect(await fetchFormMemberContext('feedback')).toEqual({profile: {}});
    expect(http.authGet).toHaveBeenCalledWith('/dynamic-forms/feedback/me/', {signal: undefined, requireFreshIdentity: true});
  });

  it('submits, reads and updates own responses', async () => {
    const payload = {version_id: 'v1', submission_key: 'k', source: {kind: 'standalone' as const}, answers: {}};
    http.authPost.mockResolvedValue({data: {id: 'r1'}});
    http.authGet.mockResolvedValue({data: {id: 'r1'}});
    http.authPut.mockResolvedValue({data: {id: 'r1'}});
    expect(await submitFormResponse('feedback', payload)).toEqual({id: 'r1'});
    expect(http.authPost).toHaveBeenCalledWith('/dynamic-forms/feedback/responses/', payload, {
      requireFreshIdentity: true,
    });
    await fetchOwnResponse('feedback', 'r/1');
    expect(http.authGet).toHaveBeenCalledWith('/dynamic-forms/feedback/responses/r%2F1/', {signal: undefined});
    await updateOwnResponse('feedback', 'r1', {version_id: 'v1', answers: {}});
    expect(http.authPut).toHaveBeenCalledWith('/dynamic-forms/feedback/responses/r1/', {version_id: 'v1', answers: {}});
  });

  it('reads, saves and deletes drafts', async () => {
    http.authGet.mockResolvedValueOnce({data: {answers: {}}});
    expect(await fetchDraft('feedback')).toEqual({answers: {}});
    http.authGet.mockRejectedValueOnce({response: {status: 404}});
    expect(await fetchDraft('feedback')).toBeNull();
    const failure = {response: {status: 500}};
    http.authGet.mockRejectedValueOnce(failure);
    await expect(fetchDraft('feedback')).rejects.toBe(failure);
    http.authPut.mockResolvedValue({data: {answers: {}}});
    await saveDraft('feedback', {version_id: 'v1', answers: {}});
    expect(http.authPut).toHaveBeenCalledWith('/dynamic-forms/feedback/draft/', {version_id: 'v1', answers: {}});
    http.authDelete.mockResolvedValue({});
    await deleteDraft('feedback');
    expect(http.authDelete).toHaveBeenCalledWith('/dynamic-forms/feedback/draft/');
  });
});
