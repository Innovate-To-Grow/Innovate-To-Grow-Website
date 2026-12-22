import {act, cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

const api = vi.hoisted(() => ({bypassMaintenance: vi.fn(), checkHealth: vi.fn()}));
vi.mock('@/lib/api', () => api);

afterEach(() => {
  cleanup();
  vi.resetModules();
  window.history.pushState({}, '', '/');
});

describe('HealthCheckProvider admin preview routes', () => {
  it.each(['/_block-preview', '/_footer-preview'])('keeps children at %s during maintenance', async (path) => {
    window.history.pushState({}, '', path);
    vi.resetModules();
    api.checkHealth.mockResolvedValue({status: 'maintenance', isHealthy: false, maintenance: true, maintenanceMessage: ''});
    const {HealthCheckProvider} = await import('@/app/MaintenanceMode/HealthCheckProvider');
    render(<HealthCheckProvider><div>preview child</div></HealthCheckProvider>);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText('preview child')).toBeTruthy();
    expect(screen.queryByText('Service Unavailable')).toBeNull();
  });
});
