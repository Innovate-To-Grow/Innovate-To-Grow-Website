import {describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse} from '../../adminStatic';
import {FRONTEND, SAVED, SCRIPTS, SIZE_PARTS, start, usePageHarness} from './winnersDisplayPage';

/**
 * The Winners display page's preview frame: the site's /_winners-preview at FRONTEND_URL with a fresh nonce, the
 * checks on its messages, the status line that calls the preview current only once the latest render is confirmed,
 * the fallback for a frame whose announcement went elsewhere, the "unavailable" notice, the busy line, a text size
 * previewed, the device widths, and a page an admin can only view.
 */
describe('Winners display preview frame', () => {
  const page = usePageHarness();

  it('frames the site\'s preview page with a fresh nonce, never srcdoc', () => {
    const {iframe, nonce} = start({base: 'https://frontend.example/site/'});

    expect(nonce).toMatch(/^[0-9a-f]{36}$/);
    expect(iframe.getAttribute('src')).toBe(`https://frontend.example/site/_winners-preview?nonce=${nonce}`);
    expect(iframe.hasAttribute('srcdoc')).toBe(false);
    SCRIPTS.forEach((script) => expect(script).not.toContain('srcdoc'));
  });

  it('posts the saved settings only to the frame that announced itself with its nonce', () => {
    const {fromFrame, toFrame, nonce, status} = start();

    fromFrame({type: 'schedule-winners-preview-ready'}, {origin: 'https://evil.example'});
    fromFrame({type: 'schedule-winners-preview-ready', nonce: 'wrong'});
    fromFrame({type: 'schedule-winners-preview-ready'}, {source: window});
    expect(toFrame).not.toHaveBeenCalled();

    fromFrame({type: 'schedule-winners-preview-ready'});

    expect(toFrame).toHaveBeenCalledWith(
      {type: 'schedule-winners-preview', nonce, seq: 1, payload: SAVED.payload, context: {}},
      FRONTEND,
    );
    expect(page.fetch()).not.toHaveBeenCalled();
    expect(status.textContent).toBe('Loading the preview…');
  });

  it('calls the preview current only when the frame confirms the latest render', () => {
    const {fromFrame, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});

    fromFrame({type: 'schedule-winners-preview-rendered', seq: 0});
    expect(status.textContent).toBe('Loading the preview…');

    fromFrame({type: 'schedule-winners-preview-rendered', seq: 1});
    expect(status.textContent).toBe('Preview: the saved settings.');
    expect(status.dataset.state).toBe('current');
  });

  it.each([
    [FRONTEND, `Preview unavailable: the site's preview page did not load (FRONTEND_URL ${FRONTEND}). Save still works.`],
    [
      'http://localhost:5173',
      "Preview unavailable: the site's preview page did not load (FRONTEND_URL http://localhost:5173). " +
        'In local development, start the frontend with npm run dev. Save still works.',
    ],
  ])('says when the frame at %s never announces itself', async (base, text) => {
    const {status} = start({base});

    await vi.advanceTimersByTimeAsync(8_000);

    expect(status.textContent).toBe(text);
  });

  it('posts once the frame has loaded when its announcement went elsewhere, until a render is confirmed', async () => {
    const {iframe, toFrame, nonce, fromFrame, status} = start();

    iframe.dispatchEvent(new Event('load'));
    await vi.advanceTimersByTimeAsync(300);
    const message = {type: 'schedule-winners-preview', nonce, seq: 1, payload: SAVED.payload, context: {}};
    expect(toFrame).toHaveBeenLastCalledWith(message, FRONTEND);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(toFrame).toHaveBeenCalledTimes(3);

    fromFrame({type: 'schedule-winners-preview-rendered', seq: 1});
    await vi.advanceTimersByTimeAsync(10_000);

    expect(toFrame).toHaveBeenCalledTimes(3);
    expect(status.textContent).toBe('Preview: the saved settings.');
  });

  it('still says unavailable when a loaded frame never confirms a render', async () => {
    const {iframe, status} = start();

    iframe.dispatchEvent(new Event('load'));
    await vi.advanceTimersByTimeAsync(8_000);

    expect(status.textContent).toBe(
      `Preview unavailable: the site's preview page did not load (FRONTEND_URL ${FRONTEND}). Save still works.`,
    );
  });

  it('shows no "Updating the preview…" for leaving a field unchanged, and sends nothing', async () => {
    const {fromFrame, ackLatest, input, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();

    input('heading').dispatchEvent(new Event('change', {bubbles: true}));

    expect((document.querySelector('[data-preview-busy]') as HTMLElement).hidden).toBe(true);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(page.fetch()).not.toHaveBeenCalled();
    expect(status.textContent).toBe('Preview: the saved settings.');
  });

  it('previews a text size soon after it is chosen and shows its errors beside its drop-down', async () => {
    const {fromFrame, ackLatest, input} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockResolvedValue(jsonResponse(400, {errors: {size_heading: ['Select a valid choice.']}}));

    input('size_heading').value = 'large';
    input('size_heading').dispatchEvent(new Event('change', {bubbles: true}));
    await vi.advanceTimersByTimeAsync(100);
    await flush();

    expect(page.fetch()).toHaveBeenCalledTimes(1);
    const sent = page.fetch().mock.calls[0][1].body as FormData;
    expect(SIZE_PARTS.map((part) => sent.get(`size_${part}`))).toEqual(['large', 'default', 'default', 'default']);
    expect(document.querySelector('[data-field-errors="size_heading"]')?.textContent).toBe('Select a valid choice.');
    expect(input('size_heading').getAttribute('aria-invalid')).toBe('true');
  });

  it('sizes the frame to the chosen device', () => {
    const {iframe} = start();
    const phone = document.querySelector('[data-device="phone"]') as HTMLButtonElement;

    phone.click();

    expect(iframe.style.width).toBe('390px');
    expect(phone.getAttribute('aria-pressed')).toBe('true');
    expect(document.querySelector('[data-device="desktop"]')?.getAttribute('aria-pressed')).toBe('false');
  });

  it('makes no requests for an admin who can only view', async () => {
    const {type, form} = start({previewUrl: ''});

    type('heading', 'Champions');
    await vi.advanceTimersByTimeAsync(1_000);

    expect(page.fetch()).not.toHaveBeenCalled();
    expect((form.querySelector('[data-reset-defaults]') as HTMLElement).hidden).toBe(true);
  });
});
