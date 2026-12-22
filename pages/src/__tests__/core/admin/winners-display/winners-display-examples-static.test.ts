import {describe, expect, it, vi} from 'vitest';

import {flush} from '../../adminStatic';
import {usePageHarness} from '../event/winnersDisplayPage';
import {EXAMPLES, answering, chips, code, example, open, rows} from './placeholdersPage';

/**
 * The Winners display page's Start from an example buttons above each HTML box (winners_display_placeholders.js), and
 * the pages that get no buttons at all. The Insert synced info buttons: winners-display-placeholders-static.test.ts.
 */
describe('Winners display examples', () => {
  const harness = usePageHarness();

  it('offers the examples above each HTML box', () => {
    open();

    const box = rows()[0].querySelector('[data-custom-html-examples]') as HTMLElement;
    expect(box.hidden).toBe(false);
    expect(box.compareDocumentPosition(code(rows()[0])) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect([...box.querySelectorAll('button')].map((button) => [button.type, button.textContent])).toEqual([
      ['button', 'Big congratulations banner'],
      ['button', 'Sponsor thank-you line'],
    ]);
  });

  it("starts a block from an example, asking first only when it holds the admin's own HTML", async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    answering(harness.fetch(), open());
    const [row] = rows();

    example(row, 'banner').click();
    example(row, 'thanks').click();
    expect(confirm).not.toHaveBeenCalled();
    expect(code(row).value).toBe(EXAMPLES[1].html);

    code(row).value = '<p>Mine</p>';
    example(row, 'banner').click();
    expect(confirm).toHaveBeenCalledWith('Replace this block\'s HTML with the “Big congratulations banner” example?');
    expect(code(row).value).toBe('<p>Mine</p>');

    confirm.mockReturnValue(true);
    example(row, 'banner').click();
    expect(code(row).value).toBe(EXAMPLES[0].html);
    expect(document.activeElement).toBe(code(row));
    example(row, 'banner').dataset.customHtmlExample = 'gone';
    row.querySelector<HTMLButtonElement>('[data-custom-html-example="gone"]')?.click();
    expect(code(row).value).toBe(EXAMPLES[0].html);
    await vi.advanceTimersByTimeAsync(400);
    await flush();
    expect((harness.fetch().mock.calls.at(-1)?.[1].body as FormData).get('custom_html-0-html')).toBe(EXAMPLES[0].html);
  });

  it('replaces an empty box without asking', () => {
    const confirm = vi.spyOn(window, 'confirm');
    open();
    const [row] = rows();

    code(row).value = '  \n';
    example(row, 'thanks').click();

    expect(confirm).not.toHaveBeenCalled();
    expect(code(row).value).toBe(EXAMPLES[1].html);
  });

  it('shows no buttons without synced info or examples', () => {
    open({vars: {custom_html_examples: '<script id="winners-custom-html-examples" type="application/json">{oops</script>'}});

    expect((rows()[0].querySelector('[data-placeholder-insert]') as HTMLElement).hidden).toBe(true);
    expect((rows()[0].querySelector('[data-custom-html-examples]') as HTMLElement).hidden).toBe(true);
  });

  it('shows no buttons to an admin who may only view the page', () => {
    open({canChange: false, previewUrl: ''});

    expect((rows()[0].querySelector('[data-placeholder-insert]') as HTMLElement).hidden).toBe(true);
    expect(chips(rows()[0])).toHaveLength(0);
    expect(rows()[0].querySelector('[data-custom-html-example]')).toBeNull();
  });
});
