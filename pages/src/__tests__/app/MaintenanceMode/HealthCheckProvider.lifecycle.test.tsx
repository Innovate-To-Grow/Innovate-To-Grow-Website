import {act, cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const api = vi.hoisted(() => ({
  bypassMaintenance: vi.fn(),
  checkHealth: vi.fn(),
}));

vi.mock('@/lib/api', () => api);

import {HealthCheckProvider} from '@/app/MaintenanceMode/HealthCheckProvider';
import {useHealthCheck} from '@/app/MaintenanceMode/context';

const healthy = {status: 'healthy', isHealthy: true, maintenance: false, maintenanceMessage: ''};
const maintenance = {status: 'maintenance', isHealthy: false, maintenance: true, maintenanceMessage: 'Upgrading'};

const Probe = () => {
  const {status, isLoading, checkNow} = useHealthCheck();
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="loading">{String(isLoading)}</span>
      <button type="button" onClick={() => void checkNow()}>
        Check now
      </button>
    </div>
  );
};

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe('HealthCheckProvider lifecycle', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    sessionStorage.clear();
  });

  it('keeps a stored bypass while still in maintenance and does not poll', async () => {
    sessionStorage.setItem('maintenance-bypass', 'true');
    api.checkHealth.mockResolvedValue(maintenance);

    render(
      <HealthCheckProvider pollingInterval={1000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await flush();
    await flush(5000);

    expect(screen.getByText('application content')).toBeInTheDocument();
    expect(screen.queryByText('Service Unavailable')).not.toBeInTheDocument();
    expect(sessionStorage.getItem('maintenance-bypass')).toBe('true');
    expect(api.checkHealth).toHaveBeenCalledTimes(1);
  });

  it('drops a stored bypass once the site is healthy again', async () => {
    sessionStorage.setItem('maintenance-bypass', 'true');
    api.checkHealth.mockResolvedValue(healthy);

    render(
      <HealthCheckProvider>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await flush();

    expect(sessionStorage.getItem('maintenance-bypass')).toBeNull();
    expect(screen.getByText('application content')).toBeInTheDocument();
  });

  it('ignores a health result that arrives after unmount', async () => {
    let resolveCheck: (value: typeof maintenance) => void = () => {};
    api.checkHealth.mockReturnValue(new Promise((resolve) => (resolveCheck = resolve)));
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});

    const {unmount} = render(
      <HealthCheckProvider pollingInterval={1000}>
        <div>application content</div>
      </HealthCheckProvider>,
    );
    await flush();
    unmount();
    await act(async () => {
      resolveCheck(maintenance);
    });
    await flush(5000);

    expect(api.checkHealth).toHaveBeenCalledTimes(1);
    expect(consoleError).not.toHaveBeenCalled();
    consoleError.mockRestore();
  });

  it.each([
    [{isHealthy: false, maintenance: true, maintenanceMessage: 'Later'}, 'maintenance'],
    [{isHealthy: true, maintenance: false, maintenanceMessage: ''}, 'healthy'],
    [{isHealthy: false, maintenance: false, maintenanceMessage: ''}, 'degraded'],
  ])('derives the status from the flags when the result carries none (%o)', async (result, expected) => {
    sessionStorage.setItem('maintenance-bypass', 'true'); // keep children (the probe) rendered in maintenance
    api.checkHealth.mockResolvedValue(result);

    render(
      <HealthCheckProvider>
        <Probe />
      </HealthCheckProvider>,
    );
    await flush();

    expect(screen.getByTestId('status')).toHaveTextContent(expected);
  });

  it('re-checks on demand through the context and reports loading meanwhile', async () => {
    api.checkHealth.mockResolvedValueOnce(healthy);
    render(
      <HealthCheckProvider>
        <Probe />
      </HealthCheckProvider>,
    );
    expect(screen.getByTestId('loading')).toHaveTextContent('true');
    await flush();
    expect(screen.getByTestId('loading')).toHaveTextContent('false');

    let resolveCheck: (value: typeof healthy) => void = () => {};
    api.checkHealth.mockReturnValueOnce(new Promise((resolve) => (resolveCheck = resolve)));
    fireEvent.click(screen.getByRole('button', {name: 'Check now'}));
    expect(screen.getByTestId('loading')).toHaveTextContent('true');

    await act(async () => {
      resolveCheck({...healthy, status: 'degraded', isHealthy: false});
    });

    expect(api.checkHealth).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('loading')).toHaveTextContent('false');
    expect(screen.getByTestId('status')).toHaveTextContent('degraded');
  });
});

describe('HealthCheckProvider in a CMS live preview', () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.resetModules();
    window.history.replaceState({}, '', '/');
  });

  it('never blocks the preview with the maintenance screen', async () => {
    vi.useFakeTimers();
    window.history.replaceState({}, '', '/about?cms_live_preview=1');
    vi.resetModules();
    const {HealthCheckProvider: PreviewProvider} = await import('@/app/MaintenanceMode/HealthCheckProvider');
    api.checkHealth.mockResolvedValue(maintenance);

    render(
      <PreviewProvider>
        <div>preview content</div>
      </PreviewProvider>,
    );
    await flush();

    expect(api.checkHealth).toHaveBeenCalled();
    expect(screen.getByText('preview content')).toBeInTheDocument();
    expect(screen.queryByText('Service Unavailable')).not.toBeInTheDocument();
  });
});
