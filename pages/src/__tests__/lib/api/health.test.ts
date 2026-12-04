import {beforeEach, describe, expect, it, vi} from 'vitest';

import {bypassMaintenance, checkHealth} from '@/lib/api/health';

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));

vi.mock('@/lib/api/api-client', () => ({
  api: {get: mocks.get, post: mocks.post},
}));

const healthy = {status: 'ok', database: 'ok', maintenance: false, maintenance_message: ''};

describe('checkHealth', () => {
  beforeEach(() => {
    mocks.get.mockReset();
  });

  it('asks /health/ with a short timeout and reports a healthy site', async () => {
    mocks.get.mockResolvedValue({data: healthy});

    await expect(checkHealth()).resolves.toEqual({
      status: 'healthy',
      isHealthy: true,
      maintenance: false,
      maintenanceMessage: '',
    });
    expect(mocks.get).toHaveBeenCalledWith('/health/', {timeout: 5000});
  });

  it('reports a 2xx answer with a non-ok status as degraded', async () => {
    mocks.get.mockResolvedValue({data: {...healthy, status: 'error', database: 'down'}});

    await expect(checkHealth()).resolves.toEqual({
      status: 'degraded',
      isHealthy: false,
      maintenance: false,
      maintenanceMessage: '',
    });
  });

  it('lets maintenance win over an ok status and keeps the message', async () => {
    mocks.get.mockResolvedValue({data: {...healthy, maintenance: true, maintenance_message: 'Back at noon'}});

    await expect(checkHealth()).resolves.toEqual({
      status: 'maintenance',
      isHealthy: false,
      maintenance: true,
      maintenanceMessage: 'Back at noon',
    });
  });

  it('treats only a literal true as maintenance and defaults a missing message to empty', async () => {
    mocks.get.mockResolvedValue({data: {status: 'ok', database: 'ok', maintenance: 'yes'}});

    await expect(checkHealth()).resolves.toEqual({
      status: 'healthy',
      isHealthy: true,
      maintenance: false,
      maintenanceMessage: '',
    });
  });

  it('reads maintenance from the body of a 503 error response', async () => {
    mocks.get.mockRejectedValue({
      response: {status: 503, data: {status: 'maintenance', maintenance: true, maintenance_message: 'Upgrading'}},
    });

    await expect(checkHealth()).resolves.toEqual({
      status: 'maintenance',
      isHealthy: false,
      maintenance: true,
      maintenanceMessage: 'Upgrading',
    });
  });

  it('defaults the maintenance message of a 503 body without one', async () => {
    mocks.get.mockRejectedValue({response: {status: 503, data: {maintenance: true}}});

    await expect(checkHealth()).resolves.toMatchObject({status: 'maintenance', maintenanceMessage: ''});
  });

  it.each([
    ['a network error without a response', new Error('Network Error')],
    ['an error response without maintenance', {response: {status: 500, data: {status: 'error', maintenance: false}}}],
    ['an error response without a body', {response: {status: 502}}],
    ['an error object whose response is undefined', {response: undefined}],
    ['a thrown string', 'boom'],
    ['a thrown null', null],
  ])('reports %s as degraded', async (_label, error) => {
    mocks.get.mockRejectedValue(error);

    await expect(checkHealth()).resolves.toEqual({
      status: 'degraded',
      isHealthy: false,
      maintenance: false,
      maintenanceMessage: '',
    });
  });
});

describe('bypassMaintenance', () => {
  beforeEach(() => {
    mocks.post.mockReset();
  });

  it('posts the password and returns the server answer', async () => {
    mocks.post.mockResolvedValue({data: {success: true}});

    await expect(bypassMaintenance('s3cret')).resolves.toEqual({success: true});
    expect(mocks.post).toHaveBeenCalledWith('/maintenance/bypass/', {password: 's3cret'});
  });

  it('returns the server refusal carried by an error response', async () => {
    mocks.post.mockRejectedValue({response: {status: 403, data: {success: false, error: 'Wrong password.'}}});

    await expect(bypassMaintenance('nope')).resolves.toEqual({success: false, error: 'Wrong password.'});
  });

  it.each([
    ['a network error', new Error('Network Error')],
    ['an error response without a body', {response: {status: 500}}],
    ['an error object whose response is undefined', {response: undefined}],
    ['a thrown null', null],
  ])('falls back to a generic refusal for %s', async (_label, error) => {
    mocks.post.mockRejectedValue(error);

    await expect(bypassMaintenance('pw')).resolves.toEqual({success: false, error: 'Unable to verify password.'});
  });
});
