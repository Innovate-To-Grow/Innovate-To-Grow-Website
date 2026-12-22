import {act, cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const api = vi.hoisted(() => ({bypassMaintenance: vi.fn(), checkHealth: vi.fn()}));
vi.mock('@/lib/api', () => api);

import {HealthCheckProvider} from '@/app/MaintenanceMode/HealthCheckProvider';

const healthy = {status: 'healthy', isHealthy: true, maintenance: false, maintenanceMessage: ''};
const down = {status: 'maintenance', isHealthy: false, maintenance: true, maintenanceMessage: 'down'};
const degraded = {status: 'degraded', isHealthy: false, maintenance: false, maintenanceMessage: ''};

const flush = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
};

describe('HealthCheckProvider audit regressions', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    api.checkHealth.mockReset();
    api.bypassMaintenance.mockReset();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('keeps polling while maintenance persists and recovers afterwards', async () => {
    api.checkHealth.mockResolvedValue(down);
    render(<HealthCheckProvider pollingInterval={10000}><div>app</div></HealthCheckProvider>);
    await flush(0);
    for (let i = 0; i < 3; i++) await flush(10000);
    expect(api.checkHealth).toHaveBeenCalledTimes(4);
    api.checkHealth.mockResolvedValue(healthy);
    await flush(10000);
    expect(screen.getByText('app')).toBeTruthy();
    expect(screen.queryByText('Service Unavailable')).toBeNull();
  });

  it('clears the degraded banner once health returns', async () => {
    api.checkHealth.mockResolvedValue(degraded);
    render(<HealthCheckProvider pollingInterval={10000}><div>app</div></HealthCheckProvider>);
    await flush(0);
    await flush(10000);
    expect(screen.getByRole('status')).toBeTruthy();
    api.checkHealth.mockResolvedValue(healthy);
    await flush(10000);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('renders when sessionStorage throws', async () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError');
    });
    api.checkHealth.mockResolvedValue(healthy);
    render(<HealthCheckProvider><div>app</div></HealthCheckProvider>);
    await flush(0);
    expect(screen.getByText('app')).toBeTruthy();
  });

  it('shows the server reason for a lockout, not Incorrect password', async () => {
    api.checkHealth.mockResolvedValue(down);
    api.bypassMaintenance.mockResolvedValue({success: false, error: 'Too many incorrect passwords. Please try again later.'});
    render(<HealthCheckProvider><div>app</div></HealthCheckProvider>);
    await flush(0);
    fireEvent.click(screen.getByText('Bypass with Password'));
    fireEvent.change(screen.getByLabelText('Bypass password'), {target: {value: 'x'}});
    fireEvent.click(screen.getByText('Enter'));
    await flush(0);
    expect(screen.getByRole('alert').textContent).toContain('Too many incorrect passwords');
  });

  it('marks the covered roots inert while maintenance shows and clears it after', async () => {
    const ids = ['menu-root', 'footer-root', 'chatbot-root'];
    ids.forEach((id) => {
      const el = document.createElement('div');
      el.id = id;
      document.body.appendChild(el);
    });
    api.checkHealth.mockResolvedValue(down);
    render(<HealthCheckProvider pollingInterval={10000}><div>app</div></HealthCheckProvider>);
    await flush(0);
    ids.forEach((id) => expect(document.getElementById(id)?.hasAttribute('inert')).toBe(true));
    api.checkHealth.mockResolvedValue(healthy);
    await flush(10000);
    ids.forEach((id) => expect(document.getElementById(id)?.hasAttribute('inert')).toBe(false));
    ids.forEach((id) => document.getElementById(id)?.remove());
  });
});
