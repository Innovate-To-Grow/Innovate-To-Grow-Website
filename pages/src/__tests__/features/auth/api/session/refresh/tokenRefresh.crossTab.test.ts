import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const server = vi.hoisted(() => ({blacklisted: new Set<string>(), current: 'refresh-0', n: 0}));

vi.mock('axios', async (importOriginal) => {
  const actual = await importOriginal<typeof import('axios')>();
  return {...actual, default: {...actual.default,
    post: vi.fn(async (_url: string, body: {refresh: string}) => {
      if (server.blacklisted.has(body.refresh) || body.refresh !== server.current) {
        throw {response: {status: 401, data: {detail: 'Token is blacklisted'}}};
      }
      // The rotation commits on the server now; the response reaches the tab a moment later.
      server.blacklisted.add(body.refresh);
      server.current = `refresh-${++server.n}`;
      const issued = {access: `access-${server.n}`, refresh: server.current};
      await new Promise((resolve) => setTimeout(resolve, 20));
      return {data: issued};
    }),
  }};
});

/** One JS context per tab: its own module state, the same localStorage, one lock manager. */
const openTab = async () => {
  vi.resetModules();
  return import('@/features/auth/api/session/tokenRefresh');
};

describe('refreshing from two tabs at once', () => {
  let queue: Promise<unknown>;
  beforeEach(() => {
    server.blacklisted.clear();
    server.current = 'refresh-0';
    server.n = 0;
    queue = Promise.resolve();
    localStorage.clear();
    localStorage.setItem('i2g_auth_session', JSON.stringify({
      version: 1, generation: 'g1', access: 'access-0', refresh: 'refresh-0',
      user: {member_uuid: 'm-1', email: 'a@example.com'}, requires_profile_completion: false,
    }));
    Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: {
        request: (_name: string, task: () => Promise<unknown>) => {
          const run = queue.then(task, task);
          queue = run.catch(() => undefined);
          return run;
        },
      },
    });
  });
  afterEach(() => {
    Reflect.deleteProperty(navigator, 'locks');
    vi.restoreAllMocks();
  });

  it('keeps the session when the other tab rotated the token first', async () => {
    const tabA = await openTab();
    const tabB = await openTab();
    const [a, b] = await Promise.all([tabA.refreshAccessToken('g1'), tabB.refreshAccessToken('g1')]);
    expect(a).not.toBeNull();
    expect(b).not.toBeNull();
    const stored = JSON.parse(localStorage.getItem('i2g_auth_session') ?? 'null');
    expect(stored?.refresh).toBe('refresh-1');
    expect(server.n).toBe(1);
  });
});
