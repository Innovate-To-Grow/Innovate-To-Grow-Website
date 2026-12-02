import {act, renderHook} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {useCopyLink} from '@/hooks/useCopyLink';

const MESSAGES = {copied: 'Link copied.', failed: 'Could not copy the link.'};
const URL_TO_COPY = 'https://i2g.example.org/past-projects/project/abc';

const setClipboard = (writeText: ((text: string) => Promise<void>) | undefined) =>
  Object.defineProperty(window.navigator, 'clipboard', {configurable: true, value: writeText ? {writeText} : undefined});

// A persistent role=status line only speaks when its text changes, so a second copy while the first message
// still shows must change the text, or the repeat is silent.
describe('useCopyLink repeated copies', () => {
  afterEach(() => {
    setClipboard(undefined);
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('changes the status on every successful copy while the message shows', async () => {
    setClipboard(vi.fn().mockResolvedValue(undefined));
    const {result} = renderHook(() => useCopyLink(MESSAGES));

    await act(() => result.current.copy(URL_TO_COPY));
    const first = result.current.status;
    await act(() => result.current.copy(URL_TO_COPY));
    const second = result.current.status;
    await act(() => result.current.copy(URL_TO_COPY));

    expect(first).toBe('Link copied.');
    expect(second).not.toBe(first);
    expect(second.trim()).toBe('Link copied.');
    expect(result.current.status).toBe(first);
    expect(result.current.tone).toBe('success');
  });

  it('changes the status on a repeated failure too', async () => {
    setClipboard(vi.fn().mockRejectedValue(new Error('denied')));
    const {result} = renderHook(() => useCopyLink(MESSAGES));

    await act(() => result.current.copy(URL_TO_COPY));
    const first = result.current.status;
    await act(() => result.current.copy(URL_TO_COPY));

    expect(first).toBe('Could not copy the link.');
    expect(result.current.status).not.toBe(first);
    expect(result.current.status.trim()).toBe(first);
    expect(result.current.tone).toBe('error');
  });

  it('shows the plain message again for a copy after the status cleared', async () => {
    vi.useFakeTimers();
    setClipboard(vi.fn().mockResolvedValue(undefined));
    const {result} = renderHook(() => useCopyLink(MESSAGES));

    await act(() => result.current.copy(URL_TO_COPY));
    act(() => vi.advanceTimersByTime(4000));
    expect(result.current.status).toBe('');
    await act(() => result.current.copy(URL_TO_COPY));

    expect(result.current.status).toBe('Link copied.');
  });
});
