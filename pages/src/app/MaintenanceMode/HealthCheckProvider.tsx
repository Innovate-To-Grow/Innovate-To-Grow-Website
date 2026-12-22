import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { bypassMaintenance, checkHealth } from '@/lib/api';
import { MaintenanceMode, type BypassOutcome } from './MaintenanceMode';
import { HealthCheckContext, type HealthCheckContextType } from './context';

const BYPASS_KEY = 'maintenance-bypass';
const IS_LIVE_PREVIEW = new URLSearchParams(window.location.search).has('cms_live_preview');
/** Admin-framed isolated preview routes; they must never be replaced by the maintenance screen. */
const ADMIN_PREVIEW_PATHS = ['/_block-preview', '/_footer-preview', '/_winners-preview'];
const IS_ADMIN_PREVIEW = IS_LIVE_PREVIEW || ADMIN_PREVIEW_PATHS.includes(window.location.pathname);

/** sessionStorage can throw (blocked site data); the bypass flag then lives only in memory. */
const readBypassFlag = (): boolean => {
  try {
    return window.sessionStorage.getItem(BYPASS_KEY) === 'true';
  } catch {
    return false;
  }
};
const writeBypassFlag = (on: boolean) => {
  try {
    if (on) window.sessionStorage.setItem(BYPASS_KEY, 'true');
    else window.sessionStorage.removeItem(BYPASS_KEY);
  } catch {
    /* storage blocked: in-memory state still applies */
  }
};

interface HealthCheckProviderProps {
  children: ReactNode;
  /** Polling interval in milliseconds when service is down (default: 10000ms) */
  pollingInterval?: number;
  /** Initial check delay in milliseconds (default: 0ms) */
  initialDelay?: number;
}

/**
 * Health check gate for the app.
 * When backend is unavailable, it renders <MaintenanceMode />.
 */
export const HealthCheckProvider = ({
  children,
  pollingInterval = 10000,
  initialDelay = 0,
}: HealthCheckProviderProps) => {
  const [status, setStatus] = useState<'healthy' | 'maintenance' | 'degraded'>('healthy');
  const [isLoading, setIsLoading] = useState(true);
  const [hasInitialized, setHasInitialized] = useState(false);
  const [maintenance, setMaintenance] = useState(false);
  const [maintenanceMessage, setMaintenanceMessage] = useState('');
  const [isBypassed, setIsBypassed] = useState(readBypassFlag);
  const mountedRef = useRef(true);

  // Set on every mount: StrictMode's dev-only unmount/remount would otherwise
  // leave the ref false and every health result would be dropped.
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const performHealthCheck = useCallback(async () => {
    const result = await checkHealth();
    if (!mountedRef.current) return result;

    // If maintenance mode was turned off while bypassed, clear bypass
    if (result.isHealthy && isBypassed) {
      setIsBypassed(false);
      writeBypassFlag(false);
    }

    setStatus(
      result.status ??
        (result.maintenance ? 'maintenance' : result.isHealthy ? 'healthy' : 'degraded'),
    );
    setMaintenance(result.maintenance);
    setMaintenanceMessage(result.maintenanceMessage);
    setIsLoading(false);
    return result;
  }, [isBypassed]);

  // Initial health check
  useEffect(() => {
    const timeoutId = setTimeout(async () => {
      await performHealthCheck();
      setHasInitialized(true);
    }, initialDelay);

    return () => clearTimeout(timeoutId);
  }, [performHealthCheck, initialDelay]);

  // Recursively schedule checks after each request completes so slow requests
  // can never overlap. Re-armed from the callback: identical results change no
  // state, so effect dependencies alone would stop after one poll.
  useEffect(() => {
    if (!hasInitialized) return;
    if (status === 'healthy') return;
    if (isBypassed) return;

    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        await performHealthCheck();
      } finally {
        if (!cancelled) timeoutId = setTimeout(tick, pollingInterval);
      }
    };
    timeoutId = setTimeout(tick, pollingInterval);

    return () => {
      cancelled = true;
      clearTimeout(timeoutId);
    };
  }, [status, hasInitialized, isBypassed, pollingInterval, performHealthCheck]);

  const checkNow = useCallback(async () => {
    setIsLoading(true);
    await performHealthCheck();
  }, [performHealthCheck]);

  const handleBypass = useCallback(async (password: string): Promise<BypassOutcome> => {
    const result = await bypassMaintenance(password);
    if (result.success) {
      setIsBypassed(true);
      writeBypassFlag(true);
      return true;
    }
    // A wrong password is the 403 'Incorrect password.'; anything else (lockout, config, network) is shown as is.
    return result.error && result.error !== 'Incorrect password.' ? result.error : false;
  }, []);

  const contextValue: HealthCheckContextType = {
    status,
    isHealthy: status === 'healthy',
    isLoading,
    maintenance,
    maintenanceMessage,
    checkNow,
  };

  // Render optimistically: show children while checking, only block on confirmed failure.
  // Before initialization completes or when healthy, render children normally.
  // Only show maintenance screen when the health check has completed and returned unhealthy.
  if (hasInitialized && status === 'maintenance' && !isBypassed && !IS_ADMIN_PREVIEW) {
    return (
      <HealthCheckContext.Provider value={contextValue}>
        <MaintenanceMode
          message={maintenanceMessage}
          maintenance={maintenance}
          onBypass={handleBypass}
        />
      </HealthCheckContext.Provider>
    );
  }

  return (
    <HealthCheckContext.Provider value={contextValue}>
      {hasInitialized && status === 'degraded' && (
        <div className="service-degraded-banner" role="status">
          Some live features are temporarily unavailable. You can continue browsing this page.
        </div>
      )}
      {children}
    </HealthCheckContext.Provider>
  );
};
