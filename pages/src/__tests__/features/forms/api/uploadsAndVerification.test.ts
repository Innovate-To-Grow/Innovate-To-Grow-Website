import {afterEach, describe, expect, it, vi} from 'vitest';
import {deleteFormUpload, sendFormCode, uploadFormFile, verifyFormCode} from '@/features/forms/api';

const http = vi.hoisted(() => ({post: vi.fn(), delete: vi.fn(), withVerifiedSend: vi.fn()}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  authApi: {post: http.post, delete: http.delete},
  withVerifiedSend: http.withVerifiedSend,
}));

const upload = {id: 'u1', name: 'a.pdf', size: 3, content_type: 'application/pdf', expires_at: '', scan_status: 'pending'};

describe('dynamic form uploads and verification API', () => {
  afterEach(() => vi.clearAllMocks());

  it('uploads one file as multipart, reporting progress and passing the abort signal', async () => {
    http.post.mockResolvedValue({data: upload});
    const progress = vi.fn();
    const controller = new AbortController();
    const file = new File(['abc'], 'a.pdf', {type: 'application/pdf'});

    await expect(uploadFormFile('feed back', {version_id: 'v1', field_id: 'q1', file}, progress, controller.signal)).resolves.toEqual(upload);

    const [path, body, config] = http.post.mock.calls[1];
    expect(path).toBe('/dynamic-forms/feed%20back/uploads/');
    expect(body).toBeInstanceOf(FormData);
    expect((body as FormData).get('version_id')).toBe('v1');
    expect((body as FormData).get('field_id')).toBe('q1');
    expect((body as FormData).get('file')).toBeInstanceOf(File);
    expect(config.signal).toBe(controller.signal);
    // A signed-in member's expired access token is refreshed first: the soft-JWT endpoint would read it as a guest.
    expect(config.requireFreshIdentity).toBe(true);
    config.onUploadProgress({loaded: 5, total: 10});
    config.onUploadProgress({loaded: 12, total: 10});
    config.onUploadProgress({loaded: 5});
    expect(progress.mock.calls).toEqual([[0.5], [1]]);
  });

  it('uploads without a progress callback', async () => {
    http.post.mockResolvedValue({data: upload});
    await uploadFormFile('f', {version_id: 'v1', field_id: 'q1', file: new File(['a'], 'a.pdf')});
    expect(() => http.post.mock.calls[1][2].onUploadProgress({loaded: 1, total: 2})).not.toThrow();
  });

  it('waits for a single session cookie before uploading across two fields', async () => {
    let ready!: () => void;
    http.post.mockImplementationOnce(() => new Promise<void>((resolve) => { ready = resolve; }))
      .mockResolvedValue({data: upload});
    const input = {version_id: 'v1', field_id: 'q1', file: new File(['a'], 'a.pdf')};
    const batch = Promise.all([uploadFormFile('f', input), uploadFormFile('f', {...input, field_id: 'q2'})]);
    expect(http.post.mock.calls).toEqual([['/dynamic-forms/f/session/', {}, {requireFreshIdentity: true}]]);
    ready();
    await expect(batch).resolves.toEqual([upload, upload]);
    expect(http.post.mock.calls.slice(1).map(([url]) => url)).toEqual(['/dynamic-forms/f/uploads/', '/dynamic-forms/f/uploads/']);
  });

  it('retries session setup after an error without sending the failed batch', async () => {
    http.post.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({data: upload});
    const input = {version_id: 'v1', field_id: 'q1', file: new File(['a'], 'a.pdf')};
    await expect(uploadFormFile('f', input)).rejects.toThrow('offline');
    expect(http.post).toHaveBeenCalledTimes(1);
    await expect(uploadFormFile('f', input)).resolves.toEqual(upload);
    expect(http.post.mock.calls[1][0]).toBe('/dynamic-forms/f/session/');
  });

  it('deletes a temporary upload', async () => {
    http.delete.mockResolvedValue({});
    await deleteFormUpload('f', 'u 1');
    expect(http.delete).toHaveBeenCalledWith('/dynamic-forms/f/uploads/u%201/', {requireFreshIdentity: true});
  });

  it.each([
    ['email', 'dynamic_form.send_email_code'],
    ['phone', 'dynamic_form.send_phone_code'],
  ] as const)('sends a form-scoped %s code through the guarded send', async (kind, operation) => {
    http.withVerifiedSend.mockImplementation(async (options: {execute: (proof: object) => Promise<unknown>}) =>
      options.execute({verification_request_id: 'r1', altcha: 'payload'}),
    );
    http.post.mockResolvedValue({data: {detail: 'sent', challenge_id: 'c1'}});

    const input = {version_id: 'v1', field_id: 'q1', destination: 'x', kind};
    await expect(sendFormCode('f', input)).resolves.toEqual({detail: 'sent', challenge_id: 'c1'});
    expect(http.withVerifiedSend).toHaveBeenCalledWith(
      expect.objectContaining({operation, destinationKind: kind, destination: 'x', extraChallenge: {form_slug: 'f', field_id: 'q1'}}),
    );
    expect(http.post).toHaveBeenCalledWith('/dynamic-forms/f/verification/send/', {
      version_id: 'v1',
      field_id: 'q1',
      destination: 'x',
      verification_request_id: 'r1',
      altcha: 'payload',
    }, {requireFreshIdentity: true});
  });

  it('verifies a form-scoped code', async () => {
    http.post.mockResolvedValue({data: {verified: true, challenge_id: 'c1', verification_token: 't'}});
    const input = {version_id: 'v1', field_id: 'q1', destination: 'x', challenge_id: 'c1', code: '123456'};
    await expect(verifyFormCode('f', input)).resolves.toEqual({verified: true, challenge_id: 'c1', verification_token: 't'});
    expect(http.post).toHaveBeenCalledWith('/dynamic-forms/f/verification/verify/', input, {requireFreshIdentity: true});
  });
});
