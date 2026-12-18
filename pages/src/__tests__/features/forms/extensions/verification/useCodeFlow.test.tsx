import {act, renderHook} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {IDLE_FLOW, useCodeFlow} from '@/features/forms/components/verification/useCodeFlow';
import {apiError} from '../../fixtures/formFixtures';

function setup(overrides: Partial<Parameters<typeof useCodeFlow<string>>[0]> = {}) {
  const options = {
    storeKey: 'flow',
    send: vi.fn().mockResolvedValue({challengeId: 'c1', destination: 'a@b.org'}),
    verify: vi.fn().mockResolvedValue('ok'),
    onVerified: vi.fn(),
    ...overrides,
  };
  return {options, hook: renderHook(() => useCodeFlow<string>(options))};
}

describe('useCodeFlow', () => {
  afterEach(() => vi.useRealTimers());

  it('does nothing on submit before a code was sent, and checks the code format', async () => {
    const {options, hook} = setup();
    await act(() => hook.result.current.submit());
    expect(options.verify).not.toHaveBeenCalled();
    await act(() => hook.result.current.sendCode());
    expect(hook.result.current.state).toMatchObject({phase: 'sent', challengeId: 'c1', destination: 'a@b.org', sends: 1});
    act(() => hook.result.current.setCode('12345'));
    await act(() => hook.result.current.submit());
    expect(hook.result.current.state.error).toBe('Enter the 6-digit code.');
    expect(options.verify).not.toHaveBeenCalled();
  });

  it('refuses an expired code', async () => {
    vi.useFakeTimers();
    const {options, hook} = setup();
    await act(() => hook.result.current.sendCode());
    act(() => hook.result.current.setCode('123456'));
    vi.advanceTimersByTime(10 * 60 * 1000);
    await act(() => hook.result.current.submit());
    expect(hook.result.current.state.error).toBe('This code has expired. Send a new code.');
    expect(options.verify).not.toHaveBeenCalled();
  });

  it('ignores a second send while one is in flight, and restores the state after a cancelled send', async () => {
    let finish: (value: unknown) => void = () => {};
    const send = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    const {hook} = setup({send: send as never});
    let first: Promise<void> = Promise.resolve();
    act(() => {
      first = hook.result.current.sendCode();
    });
    await act(() => hook.result.current.sendCode());
    expect(send).toHaveBeenCalledTimes(1);
    await act(async () => {
      finish({});
      await first;
    });
    expect(hook.result.current.state).toMatchObject({phase: 'sent', challengeId: null, destination: ''});

    send.mockImplementationOnce(() => Promise.reject(Object.assign(new Error('canceled'), {code: 'ERR_CANCELED'})));
    const before = hook.result.current.state;
    await act(() => hook.result.current.sendCode());
    expect(hook.result.current.state).toEqual(before);
  });

  it('keeps the code step after a failed resend and honours the server wait', async () => {
    const send = vi.fn().mockResolvedValueOnce({challengeId: 'c1'});
    const {hook} = setup({send});
    await act(() => hook.result.current.sendCode());
    send.mockRejectedValueOnce(Object.assign(new Error('429'), {response: {status: 429, data: {}, headers: {'retry-after': '120'}}}));
    const now = Date.now();
    await act(() => hook.result.current.sendCode());
    expect(hook.result.current.state.phase).toBe('sent');
    expect(hook.result.current.state.resendAt).toBeGreaterThanOrEqual(now + 119_000);
    expect(hook.result.current.state.error).toEqual(expect.any(String));
  });

  it('starts over after a verified code, reporting a failure of what came next', async () => {
    const onVerified = vi.fn().mockRejectedValueOnce(apiError(500, {detail: 'Could not finish.'}));
    const {options, hook} = setup({onVerified});
    await act(() => hook.result.current.sendCode());
    act(() => hook.result.current.setCode('123456'));
    await act(() => hook.result.current.submit());
    expect(options.verify).toHaveBeenCalledWith('123456', 'c1');
    expect(onVerified).toHaveBeenCalledWith('ok');
    expect(hook.result.current.state).toEqual({...IDLE_FLOW, error: 'Could not finish.'});
  });

  it('shows problems found before sending, and resets', () => {
    const {hook} = setup();
    act(() => hook.result.current.fail('Enter a valid email address.'));
    expect(hook.result.current.state.error).toBe('Enter a valid email address.');
    act(() => hook.result.current.reset());
    expect(hook.result.current.state).toEqual(IDLE_FLOW);
  });
});
