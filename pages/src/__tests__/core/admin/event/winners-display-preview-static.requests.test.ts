import {describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse} from '../../adminStatic';
import {PREVIEW_URL, SAVED, SIZE_PARTS, sentHeading, start, usePageHarness} from './winnersDisplayPage';

/**
 * The Winners display page's preview requests and form: typing waits, one request at a time with the newest settings
 * winning, the 10 s timeout, 400 / 429 / expired-session answers, Reset to defaults and the unsaved-changes guard.
 */
describe('Winners display preview requests', () => {
  const page = usePageHarness();

  it('waits for typing to pause, keeps one request in flight and shows the newest settings', async () => {
    const {fromFrame, type, posted, ackLatest, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    let answerFirst: (response: Response) => void = () => {};
    page.fetch()
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (answerFirst = resolve)))
      .mockImplementationOnce(async () =>
        jsonResponse(200, {payload: {heading: 'second'}, notes: [{level: 'warning', text: 'Show winners is off.'}]}),
      );

    type('heading', 'Ch');
    await vi.advanceTimersByTimeAsync(399);
    expect(page.fetch()).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(page.fetch()).toHaveBeenCalledTimes(1);
    expect(page.fetch().mock.calls[0][0]).toBe(PREVIEW_URL);
    expect(page.fetch().mock.calls[0][1]).toMatchObject({method: 'POST', credentials: 'same-origin'});
    expect(sentHeading(page.fetch(), 0)).toBe('Ch');

    type('heading', 'Champions');
    await vi.advanceTimersByTimeAsync(1000);
    expect(page.fetch()).toHaveBeenCalledTimes(1);

    answerFirst(jsonResponse(200, {payload: {heading: 'first'}, notes: [{level: 'info', text: 'CAP label: …'}]}));
    await vi.advanceTimersByTimeAsync(300);
    await flush();

    expect(page.fetch()).toHaveBeenCalledTimes(2);
    expect(sentHeading(page.fetch(), 1)).toBe('Champions');
    expect(posted().map((message) => message.payload)).toEqual([SAVED.payload, {heading: 'first'}, {heading: 'second'}]);
    const notes = [...document.querySelectorAll('[data-preview-notes] li')];
    expect(notes.map((note) => [note.getAttribute('data-level'), note.textContent])).toEqual([
      ['warning', 'Show winners is off.'],
    ]);
    ackLatest();
    expect(status.textContent).toBe('Preview: your unsaved settings.');
  });

  it('gives up on a request after 10 seconds', async () => {
    const {fromFrame, ackLatest, type, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) =>
          init.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))),
        ),
    );

    type('heading', 'Slow');
    await vi.advanceTimersByTimeAsync(400 + 10_000);
    await flush();

    expect(status.textContent).toBe('The preview took too long to update. It tries again at the next change.');
    expect(status.dataset.state).toBe('error');
  });

  it('shows a 400\'s errors beside the fields and keeps the last valid preview', async () => {
    const {fromFrame, ackLatest, type, input, posted, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockResolvedValue(jsonResponse(400, {errors: {heading: ['Ensure this value has at most 60 characters.']}}));

    type('heading', 'H'.repeat(61));
    await vi.advanceTimersByTimeAsync(400);
    await flush();

    expect(document.querySelector('[data-field-errors="heading"]')?.textContent).toBe(
      'Ensure this value has at most 60 characters.',
    );
    expect(input('heading').getAttribute('aria-invalid')).toBe('true');
    expect(posted()).toHaveLength(1);
    expect(status.textContent).toBe('Correct the highlighted settings. The preview shows the last valid ones.');
  });

  it('backs off after a 429 and tries again once the wait is over', async () => {
    const {fromFrame, ackLatest, type, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch()
      .mockResolvedValueOnce(jsonResponse(429, {}, {'Retry-After': '5'}))
      .mockResolvedValueOnce(jsonResponse(200, {payload: {}, notes: []}));

    type('heading', 'Busy');
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(status.textContent).toBe('Requests are limited for a moment; the preview updates in 5 seconds.');

    await vi.advanceTimersByTimeAsync(4_999);
    expect(page.fetch()).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    await flush();
    expect(page.fetch()).toHaveBeenCalledTimes(2);
  });

  it('asks to sign in again when the session has expired', async () => {
    const {fromFrame, ackLatest, type, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    const login = new Response('<html>login</html>', {status: 200});
    Object.defineProperty(login, 'redirected', {value: true});
    page.fetch().mockResolvedValue(login);

    type('heading', 'Late');
    await vi.advanceTimersByTimeAsync(400);
    await flush();

    expect(status.textContent).toBe('Sign in again to update the preview.');
  });

  it('resets the display settings to the defaults without touching the reveal', async () => {
    const {form, input, type} = start();
    page.fetch().mockResolvedValue(jsonResponse(200, {payload: {}, notes: []}));
    input('show_winners').checked = true;
    type('heading', 'Champions');
    (form.querySelector('input[value="card"]') as HTMLInputElement).checked = true;
    type('award_label_CAP', 'Typed');
    input('size_heading').value = 'large';
    input('size_track').value = 'extra_large';
    expect(document.querySelector('[data-label-source]')?.textContent).toBe(
      'Typed here: Typed (the sheet says TriCal Engineering Award)',
    );

    (form.querySelector('[data-reset-defaults]') as HTMLButtonElement).click();

    expect(input('heading').value).toBe('Winners!');
    expect((form.querySelector('input[value="line"]') as HTMLInputElement).checked).toBe(true);
    expect(input('award_label_CAP').value).toBe('');
    expect(SIZE_PARTS.map((part) => input(`size_${part}`).value)).toEqual(['default', 'default', 'default', 'default']);
    expect(input('show_winners').checked).toBe(true);
    expect(document.querySelector('[data-label-source]')?.textContent).toBe('From the sheet: TriCal Engineering Award');
    await vi.advanceTimersByTimeAsync(0);
    expect(page.fetch()).toHaveBeenCalledTimes(1);
  });

  it('asks before leaving with unsaved changes, but not when saving', () => {
    const {form, type} = start();
    const leave = () => {
      const event = new Event('beforeunload', {cancelable: true});
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(leave()).toBe(false);

    type('heading', 'Champions');
    expect(leave()).toBe(true);

    form.dispatchEvent(new Event('submit', {cancelable: true}));
    expect(leave()).toBe(false);
  });

  it('previews a form shown again after a refused Save straight away', async () => {
    start({bound: true});
    page.fetch().mockResolvedValue(jsonResponse(400, {errors: {heading: ['Too long.']}}));

    await vi.advanceTimersByTimeAsync(0);

    expect(page.fetch()).toHaveBeenCalledTimes(1);
  });
});
