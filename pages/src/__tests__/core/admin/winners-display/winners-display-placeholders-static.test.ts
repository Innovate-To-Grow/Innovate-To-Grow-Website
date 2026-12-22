import {afterEach, describe, expect, it, vi} from 'vitest';

import {flush, jsonResponse} from '../../adminStatic';
import {EXAMPLE, usePageHarness} from '../event/winnersDisplayPage';
import {GROUPS, LONG, answering, chip, chips, code, now, open, rows} from './placeholdersPage';

/**
 * The Winners display page's Insert synced info buttons above each HTML box (winners_display_placeholders.js): what
 * they offer, where an insert goes, and the buttons and the table of synced info following the values of the latest
 * preview. The Start from an example buttons: winners-display-examples-static.test.ts.
 */
describe('Winners display synced info buttons', () => {
  const harness = usePageHarness();

  afterEach(() => {
    Reflect.deleteProperty(document, 'execCommand');
  });

  it('offers the synced info above each HTML box, the track winners folded away', () => {
    open();

    const [row] = rows();
    const insert = row.querySelector('[data-placeholder-insert]') as HTMLDetailsElement;
    expect(insert.hidden).toBe(false);
    expect(insert.compareDocumentPosition(code(row)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect([...row.querySelectorAll('[role="group"]')].map((group) => group.getAttribute('aria-label'))).toEqual([
      'This event',
      'Grand award 1 (CAP)',
      'Track winner 1 (CSE)',
    ]);
    expect(chips(row).map((button) => button.textContent)).toEqual([
      'Event name — Fall',
      'Heading — Winners!',
      'Winner 1 — CAP-202: Once Upon a Spine',
      "Winner 1's project — Once Upon a Spine",
      'Award 1 — TriCal Engineering Award',
      'Track winner 1 — CSE-420: No Edge Left Behind, controlle…',
      "Track winner 1's track — Track 5",
      "Track winner 1's topic — (blank)",
    ]);
    expect(chips(row).every((button) => button.type === 'button')).toBe(true);
    expect(chip(row, '{{track winner 1}}').title).toBe(`Adds {{track winner 1}}, which shows: ${LONG}`);
    expect(chip(row, '{{track 1 topic}}').title).toBe('Adds {{track 1 topic}}, which is blank now');
    const folded = row.querySelector('.winners-placeholder-tracks') as HTMLDetailsElement;
    expect([folded.open, folded.querySelector('summary')?.textContent]).toEqual([false, 'Track winners (1)']);
  });

  it('adds synced info at the end until the admin puts the cursor in the box, and previews it', async () => {
    answering(harness.fetch(), open());
    const [row] = rows();

    // Tabbing into the box puts no cursor of the admin's own in it.
    code(row).setSelectionRange(0, 0);
    code(row).dispatchEvent(new KeyboardEvent('keyup', {bubbles: true, key: 'Tab'}));
    chip(row, '{{winner 1}}').click();
    chip(row, '{{award 1}}').click();

    expect(code(row).value).toBe(`${EXAMPLE}{{winner 1}}{{award 1}}`);
    expect(document.activeElement).toBe(code(row));
    expect(code(row).selectionStart).toBe(code(row).value.length);
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect((harness.fetch().mock.calls[0][1].body as FormData).get('custom_html-0-html')).toBe(code(row).value);
  });

  it('adds it where the admin put the cursor, in place of a selection', () => {
    open();
    const field = code(rows()[0]);
    field.value = '<p>Hello !</p>';

    field.setSelectionRange(9, 9);
    field.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
    chip(rows()[0], '{{winner 1 name}}').click();
    expect(field.value).toBe('<p>Hello {{winner 1 name}}!</p>');
    expect(field.selectionStart).toBe(9 + '{{winner 1 name}}'.length);

    field.setSelectionRange(3, 8);
    field.dispatchEvent(new KeyboardEvent('keyup', {bubbles: true, key: 'ArrowLeft'}));
    chip(rows()[0], '{{heading}}').click();
    expect(field.value).toBe('<p>{{heading}} {{winner 1 name}}!</p>');
  });

  it("uses the browser's own edit where it has one, so Undo works, and keeps the cursor in the box", () => {
    open();
    const field = code(rows()[0]);
    const execCommand = vi.fn((_command: string, _ui: boolean, text: string) => {
      field.setRangeText(text, field.selectionStart, field.selectionEnd, 'end');
      return true;
    });
    Object.defineProperty(document, 'execCommand', {configurable: true, value: execCommand});
    const input = vi.fn();
    field.addEventListener('input', input);

    const press = new MouseEvent('mousedown', {bubbles: true, cancelable: true});
    chip(rows()[0], '{{award 1}}').dispatchEvent(press);
    chip(rows()[0], '{{award 1}}').click();

    expect(press.defaultPrevented).toBe(true);
    expect(execCommand).toHaveBeenCalledWith('insertText', false, '{{award 1}}');
    expect(field.value).toBe(`${EXAMPLE}{{award 1}}`);
    expect(input).not.toHaveBeenCalled();

    Object.defineProperty(document, 'execCommand', {configurable: true, value: () => { throw new Error('unsupported'); }});
    chip(rows()[0], '{{heading}}').click();
    expect(field.value).toBe(`${EXAMPLE}{{award 1}}{{heading}}`);
    expect(input).toHaveBeenCalledTimes(1);
  });

  it('gives a block added later its buttons', () => {
    open();

    (document.querySelector('[data-custom-html-add]') as HTMLButtonElement).click();

    const added = rows()[1];
    expect(chips(added)).toHaveLength(8);
    expect((added.querySelector('[data-custom-html-examples]') as HTMLElement).hidden).toBe(false);
    chip(added, '{{winner 1}}').click();
    expect([code(rows()[0]).value, code(added).value]).toEqual([EXAMPLE, `${EXAMPLE}{{winner 1}}`]);
  });

  it('follows the values of the latest preview: the buttons and the table', async () => {
    const page = open();
    const renamed = [{...GROUPS[0], entries: [GROUPS[0].entries[0], {...GROUPS[0].entries[1], value: 'Champions'}]}, ...GROUPS.slice(1)];
    answering(harness.fetch(), page, renamed);
    const kept = chip(rows()[0], '{{heading}}');
    expect(now()).toBe('Winners!');

    page.type('heading', 'Champions');
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(chip(rows()[0], '{{heading}}')).toBe(kept);
    expect([kept.textContent, now()]).toEqual(['Heading — Champions', 'Champions']);

    harness.fetch().mockResolvedValue(jsonResponse(200, {payload: {}, notes: [], placeholders: GROUPS.slice(0, 1)}));
    page.type('heading', 'Winners');
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(chips(rows()[0])).toHaveLength(2);
    expect(rows()[0].querySelector('.winners-placeholder-tracks')).toBeNull();

    harness.fetch().mockResolvedValue(jsonResponse(200, {payload: {}, notes: []}));
    page.type('heading', 'Winners!!');
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect(chips(rows()[0])).toHaveLength(2);
  });
});
