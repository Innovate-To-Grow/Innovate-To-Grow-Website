/// <reference types="node" />
// Dynamic form builder: Move up/down buttons, Alt+Arrow keys, HTML5 drag and drop, and section / page-break groups.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {mountBuilder, paletteButton, press, section, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

const three = () => [shortText('q_aaaaaaaa', 'Alpha'), shortText('q_bbbbbbbb', 'Bravo'), shortText('q_cccccccc', 'Charlie')];
const schemaIds = (b: ReturnType<typeof mountBuilder>) => b.items().map((item) => item.id);

describe('keyboard reordering', () => {
  it('moves with the Move up / Move down buttons, disabled at the ends', () => {
    const b = mountBuilder({items: three()});
    expect(b.action('q_aaaaaaaa', 'move-up').disabled).toBe(true);
    expect(b.action('q_cccccccc', 'move-down').disabled).toBe(true);

    b.action('q_bbbbbbbb', 'move-up').focus();
    b.action('q_bbbbbbbb', 'move-up').click();

    expect(schemaIds(b)).toEqual(['q_bbbbbbbb', 'q_aaaaaaaa', 'q_cccccccc']);
    expect(b.ids()).toEqual(schemaIds(b));
    // The moved card's Move up button is now disabled, so focus follows the card itself.
    expect(document.activeElement).toBe(b.card('q_bbbbbbbb'));
    expect(b.live()).toBe('Moved \u201cBravo\u201d to position 1 of 3.');

    b.action('q_bbbbbbbb', 'move-down').focus();
    b.action('q_bbbbbbbb', 'move-down').click();
    expect(schemaIds(b)).toEqual(['q_aaaaaaaa', 'q_bbbbbbbb', 'q_cccccccc']);
    expect(document.activeElement).toBe(b.action('q_bbbbbbbb', 'move-down'));
  });

  it('moves the focused card with Alt+ArrowUp / Alt+ArrowDown and keeps focus on it', () => {
    const b = mountBuilder({items: three()});
    b.card('q_aaaaaaaa').focus();

    const down = press(b.card('q_aaaaaaaa'), 'ArrowDown', {altKey: true});
    expect(down.defaultPrevented).toBe(true);
    press(document.activeElement as Element, 'ArrowDown', {altKey: true});

    expect(schemaIds(b)).toEqual(['q_bbbbbbbb', 'q_cccccccc', 'q_aaaaaaaa']);
    expect(document.activeElement).toBe(b.card('q_aaaaaaaa'));
    expect(b.live()).toBe('Moved \u201cAlpha\u201d to position 3 of 3.');
    press(b.card('q_aaaaaaaa'), 'ArrowUp', {altKey: true});
    expect(schemaIds(b)).toEqual(['q_bbbbbbbb', 'q_aaaaaaaa', 'q_cccccccc']);
    expect(b.card('q_aaaaaaaa').getAttribute('aria-keyshortcuts')).toBe('Alt+ArrowUp Alt+ArrowDown');
  });

  it('ignores Alt+Arrow typed inside a text field and plain arrows on a card', () => {
    const b = mountBuilder({items: three()});
    b.action('q_bbbbbbbb', 'toggle').click();
    press(b.control('q_bbbbbbbb', 'label'), 'ArrowUp', {altKey: true});
    press(b.card('q_bbbbbbbb'), 'ArrowUp');
    expect(schemaIds(b)).toEqual(['q_aaaaaaaa', 'q_bbbbbbbb', 'q_cccccccc']);
  });
});

describe('drag and drop', () => {
  function drag(type: string, target: Element, clientY = 0) {
    const event = new MouseEvent(type, {bubbles: true, cancelable: true, clientY});
    const data = {effectAllowed: '', dropEffect: '', setData: vi.fn(), setDragImage: vi.fn()};
    Object.defineProperty(event, 'dataTransfer', {value: data});
    target.dispatchEvent(event);
    return {event, data};
  }
  const rect = (card: HTMLElement, top: number) =>
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({top, height: 40, bottom: top + 40} as DOMRect);

  it('shows a drop line and drops after the lower half of a card', () => {
    const b = mountBuilder({items: three()});
    const handle = b.card('q_aaaaaaaa').querySelector('[data-df-drag-handle]') as HTMLElement;
    rect(b.card('q_cccccccc'), 100);

    const start = drag('dragstart', handle);
    expect(start.data.setData).toHaveBeenCalledWith('text/plain', 'q_aaaaaaaa');
    expect(b.card('q_aaaaaaaa').classList.contains('is-dragging')).toBe(true);
    const over = drag('dragover', b.card('q_cccccccc'), 130);
    expect(over.event.defaultPrevented).toBe(true);
    expect(b.card('q_cccccccc').classList.contains('df-drop-after')).toBe(true);
    drag('drop', b.card('q_cccccccc'), 130);

    expect(schemaIds(b)).toEqual(['q_bbbbbbbb', 'q_cccccccc', 'q_aaaaaaaa']);
    expect(document.querySelector('.df-drop-after, .df-drop-before, .is-dragging')).toBeNull();
    expect(document.activeElement).toBe(b.card('q_aaaaaaaa'));
  });

  it('drops before the upper half of a card and clears the line when the drag ends elsewhere', () => {
    const b = mountBuilder({items: three()});
    rect(b.card('q_aaaaaaaa'), 0);
    drag('dragstart', b.card('q_cccccccc').querySelector('[data-df-drag-handle]') as HTMLElement);
    drag('dragover', b.card('q_aaaaaaaa'), 5);
    expect(b.card('q_aaaaaaaa').classList.contains('df-drop-before')).toBe(true);
    drag('drop', b.card('q_aaaaaaaa'), 5);
    expect(schemaIds(b)).toEqual(['q_cccccccc', 'q_aaaaaaaa', 'q_bbbbbbbb']);

    drag('dragstart', b.card('q_aaaaaaaa').querySelector('[data-df-drag-handle]') as HTMLElement);
    drag('dragover', b.card('q_bbbbbbbb'), 999);
    drag('dragend', b.card('q_aaaaaaaa'));
    expect(document.querySelector('.df-drop-after, .df-drop-before')).toBeNull();
    expect(schemaIds(b)).toEqual(['q_cccccccc', 'q_aaaaaaaa', 'q_bbbbbbbb']);
  });

  it('ignores drags that do not start on a handle', () => {
    const b = mountBuilder({items: three()});
    drag('dragstart', b.card('q_aaaaaaaa'));
    const over = drag('dragover', b.card('q_cccccccc'), 999);
    expect(over.event.defaultPrevented).toBe(false);
  });
});

describe('sections and page breaks', () => {
  const grouped = () => [shortText('q_aaaaaaaa', 'Intro'), section('q_ssssssss', 'Team'), shortText('q_bbbbbbbb', 'Lead'),
    shortText('q_cccccccc', 'Size'), {id: 'q_pppppppp', type: 'page_break', label: '', text: ''}, shortText('q_dddddddd', 'Budget')];

  it('groups the cards after a section or page break and numbers pages', () => {
    const b = mountBuilder({items: grouped()});
    const isGrouped = (id: string) => b.card(id).classList.contains('df-card--grouped');
    expect(['q_aaaaaaaa', 'q_bbbbbbbb', 'q_cccccccc', 'q_dddddddd'].map(isGrouped)).toEqual([false, true, true, true]);
    expect(b.card('q_ssssssss').classList.contains('df-card--group-start')).toBe(true);
    expect(b.card('q_pppppppp').querySelector('[data-df-title-for]')?.textContent).toBe('Page 2');
  });

  it('collapses a group (members hidden) and expands it again', () => {
    const b = mountBuilder({items: grouped()});
    b.action('q_ssssssss', 'toggle-group').click();
    expect([b.card('q_bbbbbbbb').hidden, b.card('q_cccccccc').hidden, b.card('q_dddddddd').hidden]).toEqual([true, true, false]);
    expect(b.card('q_ssssssss').querySelector('.df-card__hidden-count')?.textContent).toBe('2 items hidden');
    expect(b.action('q_ssssssss', 'toggle-group').getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(b.action('q_ssssssss', 'toggle-group'));

    b.action('q_ssssssss', 'toggle-group').click();
    expect(b.card('q_bbbbbbbb').hidden).toBe(false);
  });

  it('copies a section after its group and opens a collapsed group that receives a new item', () => {
    const b = mountBuilder({items: grouped()});
    b.action('q_ssssssss', 'duplicate').click();
    const copy = schemaIds(b)[4];
    expect(schemaIds(b)).toEqual(['q_aaaaaaaa', 'q_ssssssss', 'q_bbbbbbbb', 'q_cccccccc', copy, 'q_pppppppp', 'q_dddddddd']);
    expect(b.items()[4]).toEqual({id: copy, type: 'section', label: 'Team', text: ''});

    b.action('q_ssssssss', 'toggle-group').click();
    b.card('q_ssssssss').focus();
    paletteButton('short_text').click();
    const added = schemaIds(b)[2];
    expect(b.card(added).hidden).toBe(false);
    expect(b.card('q_bbbbbbbb').hidden).toBe(false);
    expect(document.activeElement).toBe(b.control(added, 'label'));
  });

  it('keeps the card name for assistive technology in step with typing', () => {
    const b = mountBuilder({items: grouped()});
    b.action('q_bbbbbbbb', 'toggle').click();
    typeInto(b.control('q_bbbbbbbb', 'label'), 'Team lead');
    expect(b.card('q_bbbbbbbb').getAttribute('aria-label')).toBe('Item 3 of 6: Team lead (Short answer)');
  });

  it('expands a collapsed group when a card is moved into it', () => {
    const b = mountBuilder({items: grouped()});
    b.action('q_ssssssss', 'toggle-group').click();
    b.card('q_aaaaaaaa').focus();
    press(b.card('q_aaaaaaaa'), 'ArrowDown', {altKey: true});
    expect(schemaIds(b).slice(0, 2)).toEqual(['q_ssssssss', 'q_aaaaaaaa']);
    expect(b.card('q_aaaaaaaa').hidden).toBe(false);
    expect(b.card('q_bbbbbbbb').hidden).toBe(false);
    expect(document.activeElement).toBe(b.card('q_aaaaaaaa'));
  });

  it('never hides items when a collapsed section is moved past them', () => {
    const b = mountBuilder({items: grouped()});
    b.action('q_ssssssss', 'toggle-group').click();
    b.action('q_pppppppp', 'toggle-group').click();
    b.action('q_ssssssss', 'move-up').click();
    expect(schemaIds(b).slice(0, 2)).toEqual(['q_ssssssss', 'q_aaaaaaaa']);
    expect(b.cards().filter((card) => card.hidden)).toEqual([b.card('q_dddddddd')]);
    // A break moved down hands the items it passes to the (collapsed) group above: that group opens.
    b.action('q_ssssssss', 'toggle-group').click();
    b.action('q_pppppppp', 'move-down').click();
    expect(schemaIds(b).slice(-2)).toEqual(['q_dddddddd', 'q_pppppppp']);
    expect(b.cards().filter((card) => card.hidden)).toEqual([]);
  });
});
