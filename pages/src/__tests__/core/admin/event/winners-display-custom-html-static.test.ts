import {describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse} from '../../adminStatic';
import {EXAMPLE, start, usePageHarness} from './winnersDisplayPage';

/**
 * The Winners display page's Custom HTML card (winners_display_custom_html.js): Add HTML block with the example, Move
 * up / down, Remove and Insert example, the fields numbered in page order, and the preview and the unsaved-changes guard
 * following those changes (winners_display_form.js).
 */
const rows = () => [...document.querySelectorAll<HTMLElement>('[data-custom-html-list] > [data-custom-html-row]')];
const button = (scope: ParentNode, selector: string) => scope.querySelector(`[data-custom-html-${selector}]`) as HTMLButtonElement;
const code = (row: HTMLElement) => row.querySelector('textarea') as HTMLTextAreaElement;
const field = (form: HTMLFormElement, name: string) => form.elements.namedItem(name) as HTMLInputElement;
const addButton = () => document.querySelector('[data-custom-html-add]') as HTMLButtonElement;
const leave = () => {
  const event = new Event('beforeunload', {cancelable: true});
  window.dispatchEvent(event);
  return event.defaultPrevented;
};

describe('Winners display custom HTML', () => {
  const page = usePageHarness();

  it('shows the block tools and names each button after its block', () => {
    start({savedBlock: true});

    const [row] = rows();
    expect(addButton().hidden).toBe(false);
    expect([...row.querySelectorAll<HTMLElement>('[data-custom-html-tools]')].map((tools) => tools.hidden)).toEqual([false, false]);
    expect(row.querySelector('[data-custom-html-number]')?.textContent).toBe('1');
    expect(button(row, 'move=up').disabled && button(row, 'move=down').disabled).toBe(true);
    expect(button(row, 'remove').getAttribute('aria-label')).toBe('Remove block 1');
    expect((document.querySelector('[data-custom-html-empty]') as HTMLElement).hidden).toBe(true);
  });

  it('adds a block that starts as the example, numbered after the others, and previews it', async () => {
    const {form, fromFrame, ackLatest} = start({savedBlock: true});
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockResolvedValue(jsonResponse(200, {payload: {}, notes: []}));

    addButton().click();

    const added = rows()[1];
    expect(added.querySelector('[data-custom-html-number]')?.textContent).toBe('2');
    expect(code(added).name).toBe('custom_html-1-html');
    expect(code(added).value).toBe(EXAMPLE);
    expect(added.querySelector(`label[for="id_custom_html-1-html"]`)).not.toBeNull();
    expect(added.querySelector('[data-field-errors="custom_html-1-position"]')).not.toBeNull();
    const id = field(form, 'custom_html-1-id').value;
    expect(id).toMatch(/^[A-Za-z0-9_-]{1,40}$/);
    expect(id).not.toBe('saved-1');
    expect(document.activeElement).toBe(code(added));
    expect(button(rows()[0], 'move=down').disabled).toBe(false);

    await vi.advanceTimersByTimeAsync(100);
    await flush();
    const body = page.fetch().mock.calls[0][1].body as FormData;
    expect([body.get('custom_html-1-html'), body.get('custom_html-1-position'), body.get('custom_html-1-enabled')]).toEqual([
      EXAMPLE,
      'end_of_section',
      'on',
    ]);
  });

  it('moves a block and renumbers the fields, so the page order is the stored order', () => {
    const {form} = start({savedBlock: true});
    addButton().click();
    code(rows()[0]).value = 'A';
    code(rows()[1]).value = 'B';

    button(rows()[1], 'move=up').click();

    expect(rows().map((row) => code(row).value)).toEqual(['B', 'A']);
    expect([field(form, 'custom_html-0-html').value, field(form, 'custom_html-1-html').value]).toEqual(['B', 'A']);
    expect(field(form, 'custom_html-0-id').value).not.toBe('saved-1');
    expect(document.activeElement).toBe(button(rows()[0], 'move=down'));
  });

  it('removes a block, asking first only when it holds more than the example', () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    start({savedBlock: true});
    addButton().click();

    button(rows()[1], 'remove').click();
    expect(rows()).toHaveLength(1);
    expect(confirm).not.toHaveBeenCalled();

    code(rows()[0]).value = '<p>Our own words</p>';
    button(rows()[0], 'remove').click();
    expect(confirm).toHaveBeenCalledWith('Remove this block and its HTML?');
    expect(rows()).toHaveLength(1);

    confirm.mockReturnValue(true);
    button(rows()[0], 'remove').click();
    expect(rows()).toHaveLength(0);
    expect((document.querySelector('[data-custom-html-empty]') as HTMLElement).hidden).toBe(false);
    expect(document.activeElement).toBe(addButton());
  });

  it('puts the example back after asking, and previews it once typing would have paused', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const {fromFrame, ackLatest} = start({savedBlock: true});
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockResolvedValue(jsonResponse(200, {payload: {}, notes: []}));
    const [row] = rows();
    code(row).value = 'Mine';
    code(row).dispatchEvent(new Event('input', {bubbles: true}));
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(page.fetch()).toHaveBeenCalledTimes(1);

    button(row, 'example').click();
    expect(confirm).toHaveBeenCalledWith('Replace this block\'s HTML with the example?');
    expect(code(row).value).toBe('Mine');

    confirm.mockReturnValue(true);
    button(row, 'example').click();
    expect(code(row).value).toBe(EXAMPLE);
    expect(document.activeElement).toBe(code(row));
    await vi.advanceTimersByTimeAsync(399);
    expect(page.fetch()).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(page.fetch()).toHaveBeenCalledTimes(2);
  });

  it('stops adding at the most blocks a section takes', () => {
    start({maxBlocks: 2});

    addButton().click();
    addButton().click();
    addButton().click();

    expect(rows()).toHaveLength(2);
    expect(addButton().disabled).toBe(true);
    expect((document.querySelector('[data-custom-html-limit]') as HTMLElement).hidden).toBe(false);
  });

  it('counts added blocks and a changed position as unsaved changes', () => {
    const {form} = start({savedBlock: true});
    expect(leave()).toBe(false);

    field(form, 'custom_html-0-position').value = 'after_heading';
    expect(leave()).toBe(true);
    field(form, 'custom_html-0-position').value = 'end_of_section';
    expect(leave()).toBe(false);

    addButton().click();
    expect(leave()).toBe(true);
  });

  it('shows a 400\'s errors beside the block fields', async () => {
    const {form, fromFrame, ackLatest} = start({savedBlock: true});
    fromFrame({type: 'schedule-winners-preview-ready'});
    ackLatest();
    page.fetch().mockResolvedValue(
      jsonResponse(400, {errors: {'custom_html-0-html': ['Too long.'], __all__: ['At most 10 blocks.']}}),
    );

    code(rows()[0]).value = 'x';
    code(rows()[0]).dispatchEvent(new Event('input', {bubbles: true}));
    await vi.advanceTimersByTimeAsync(400);
    await flush();

    expect(document.querySelector('[data-field-errors="custom_html-0-html"]')?.textContent).toBe('Too long.');
    expect(field(form, 'custom_html-0-html').getAttribute('aria-invalid')).toBe('true');
    expect(document.querySelector('[data-field-errors="__all__"]')?.textContent).toBe('At most 10 blocks.');
  });
});
