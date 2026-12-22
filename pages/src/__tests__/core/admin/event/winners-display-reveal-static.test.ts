import {describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse} from '../../adminStatic';
import {start, usePageHarness} from './winnersDisplayPage';

/**
 * The Winners display page's typed confirmation (winners_display_form.js): the box shows, and its phrase is required,
 * only while Show winners differs from the saved value, so every other Save stays one click. The phrase is not a
 * setting: typing it neither updates the preview nor reaches the preview's request.
 */
describe('Winners display reveal confirmation', () => {
  const page = usePageHarness();
  const box = () => document.querySelector('[data-reveal-confirm]') as HTMLElement;
  const tick = (checkbox: HTMLInputElement, checked: boolean) => {
    checkbox.checked = checked;
    checkbox.dispatchEvent(new Event('change', {bubbles: true}));
  };
  const asked = (phrase: HTMLInputElement) => ({shown: !box().hidden, enabled: !phrase.disabled, required: phrase.required});

  it.each([
    ['off', false],
    ['on', true],
  ])('with Show winners saved %s, asks for the phrase only while the checkbox differs', (_saved, shown) => {
    const {input} = start({shown});
    const phrase = input('reveal_confirm');
    expect(asked(phrase)).toEqual({shown: false, enabled: false, required: false});

    tick(input('show_winners'), !shown);
    expect(asked(phrase)).toEqual({shown: true, enabled: true, required: true});

    tick(input('show_winners'), shown);
    expect(asked(phrase)).toEqual({shown: false, enabled: false, required: false});
  });

  it('starts open on a page that comes back with Show winners changed (a refused Save)', () => {
    const {input} = start({bound: true, shown: false, checked: true});

    expect(asked(input('reveal_confirm'))).toEqual({shown: true, enabled: true, required: true});
  });

  it('Reset to defaults leaves Show winners, and so the box, alone', () => {
    const {input} = start();
    tick(input('show_winners'), true);

    (document.querySelector('[data-reset-defaults]') as HTMLButtonElement).click();

    expect(input('show_winners').checked).toBe(true);
    expect(asked(input('reveal_confirm'))).toEqual({shown: true, enabled: true, required: true});
  });

  it('typing the phrase does not hold back the preview of the checkbox it confirms', async () => {
    const {fromFrame, ackLatest, type, input} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockImplementation(async () => jsonResponse(200, {payload: {show_winners: true}, notes: []}));

    tick(input('show_winners'), true);
    await vi.advanceTimersByTimeAsync(50);
    type('reveal_confirm', 'show');
    input('reveal_confirm').dispatchEvent(new Event('change', {bubbles: true}));
    await vi.advanceTimersByTimeAsync(50);

    expect(page.fetch()).toHaveBeenCalledTimes(1);
  });

  it('a phrase left in the box when the checkbox goes back is not an unsaved change', async () => {
    const {fromFrame, ackLatest, type, input, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockImplementation(async () => jsonResponse(200, {payload: {}, notes: []}));

    tick(input('show_winners'), true);
    type('reveal_confirm', 'show winners');
    tick(input('show_winners'), false);
    await vi.advanceTimersByTimeAsync(100);
    await flush();
    ackLatest();

    expect(page.fetch()).not.toHaveBeenCalled();
    expect(status.textContent).toBe('Preview: the saved settings.');
    const leaving = new Event('beforeunload', {cancelable: true});
    window.dispatchEvent(leaving);
    expect(leaving.defaultPrevented).toBe(false);
  });

  it('typing the phrase neither updates the preview nor reaches its request', async () => {
    const {fromFrame, ackLatest, type, input, status} = start();
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockImplementation(async () => jsonResponse(200, {payload: {show_winners: true}, notes: []}));
    const busy = document.querySelector('[data-preview-busy]') as HTMLElement;

    tick(input('show_winners'), true);
    await vi.advanceTimersByTimeAsync(100);
    await flush();
    ackLatest();
    expect(page.fetch()).toHaveBeenCalledTimes(1);
    expect(status.textContent).toBe('Preview: your unsaved settings.');

    type('reveal_confirm', 'show winners');
    input('reveal_confirm').dispatchEvent(new Event('change', {bubbles: true}));
    expect(busy.hidden).toBe(true);
    await vi.advanceTimersByTimeAsync(5000);
    await flush();
    expect(page.fetch()).toHaveBeenCalledTimes(1);
    expect(status.textContent).toBe('Preview: your unsaved settings.');

    type('heading', 'Champions');
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(page.fetch()).toHaveBeenCalledTimes(2);
    const body = page.fetch().mock.calls[1][1].body as FormData;
    expect([body.get('heading'), body.get('show_winners'), body.has('reveal_confirm')]).toEqual(['Champions', 'on', false]);
    expect(input('reveal_confirm').value).toBe('show winners');
  });
});
