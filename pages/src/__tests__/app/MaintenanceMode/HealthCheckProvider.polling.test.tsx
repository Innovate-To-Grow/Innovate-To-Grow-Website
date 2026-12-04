import {
  act,
  cleanup,
  render,
  screen,
} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const api = vi.hoisted(() => ({
  bypassMaintenance: vi.fn(),
  checkHealth: vi.fn(),
}));

vi.mock('@/lib/api', () => api);

import {HealthCheckProvider} from '@/app/MaintenanceMode/HealthCheckProvider';

const healthy = {
  status: 'healthy',
  isHealthy: true,
  maintenance: false,
  maintenanceMessage: '',
};
const unhealthy = {
  status: 'maintenance',
  isHealthy: false,
  maintenance: true,
  maintenanceMessage: 'Scheduled database maintenance',
};

describe('HealthCheckProvider', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    sessionStorage.clear();
    api.checkHealth.mockResolvedValue(healthy);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
  });

  async function runInitialCheck() {
    await act(async () => {
      await vi.runOnlyPendingTimersAsync();
    });
  }

  it('polls while unhealthy and stops polling on unmount', async () => {
    api.checkHealth.mockResolvedValue(unhealthy);
    const {unmount} = render(
      <HealthCheckProvider pollingInterval={5000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await runInitialCheck();

    expect(api.checkHealth).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4999);
    });
    expect(api.checkHealth).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(api.checkHealth).toHaveBeenCalledTimes(2);

    unmount();
    await vi.advanceTimersByTimeAsync(20000);
    expect(api.checkHealth).toHaveBeenCalledTimes(2);
  });

  it('keeps content visible for a degraded (non-maintenance) failure', async () => {
    api.checkHealth.mockResolvedValue({
      status: 'degraded',
      isHealthy: false,
      maintenance: false,
      maintenanceMessage: '',
    });
    render(
      <HealthCheckProvider>
        <div>application content</div>
      </HealthCheckProvider>,
    );

    await runInitialCheck();

    expect(screen.getByText('application content')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('temporarily unavailable');
    expect(screen.queryByText('Service Unavailable')).not.toBeInTheDocument();
  });

  it('recovers without reloading the page', async () => {
    api.checkHealth
      .mockResolvedValueOnce({
        status: 'degraded',
        isHealthy: false,
        maintenance: false,
        maintenanceMessage: '',
      })
      .mockResolvedValueOnce(healthy);
    render(
      <HealthCheckProvider pollingInterval={5000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await runInitialCheck();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });

    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.getByText('application content')).toBeInTheDocument();
  });

  it('cancels a delayed initial check when unmounted before it runs', async () => {
    const {unmount} = render(
      <HealthCheckProvider initialDelay={5000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );

    unmount();
    await vi.advanceTimersByTimeAsync(10000);

    expect(api.checkHealth).not.toHaveBeenCalled();
  });

  it('does not poll while healthy', async () => {
    render(
      <HealthCheckProvider pollingInterval={5000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await runInitialCheck();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30000);
    });

    expect(api.checkHealth).toHaveBeenCalledTimes(1);
  });
});
