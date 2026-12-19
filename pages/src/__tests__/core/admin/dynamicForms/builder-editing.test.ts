/// <reference types="node" />
// Dynamic form builder: adding, editing, duplicating and deleting items, and the schema it writes.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {choose, mountBuilder, paletteButton, press, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

const ID = /^q_[0-9a-f]{8}$/;

describe('adding items from the palette', () => {
  it('groups the palette by category and adds a question with registry defaults', () => {
    const b = mountBuilder();

    const headings = [...document.querySelectorAll('.df-palette__heading')].map((node) => node.textContent);
    expect(headings).toEqual(['Text and identity', 'Numeric and choice', 'Date and time', 'Other inputs', 'Layout']);
    expect(document.querySelector('[data-df-empty]')?.hasAttribute('hidden')).toBe(false);
    paletteButton('short_text').click();

    const [item] = b.items();
    expect(item.id).toMatch(ID);
    expect(item).toEqual({
      id: item.id, type: 'short_text', label: 'Untitled question', help_text: '', placeholder: '', required: false,
      default: null, error_message: '', config: {max_length: 300}, source: 'user_input',
      account: {profile_field: null, allow_inline_edit: true}, verification: {mode: 'none', accept_account_verified: true},
    });
    expect(document.activeElement).toBe(b.control(item.id, 'label'));
    expect(b.card(item.id).querySelector('.df-card__body')?.hasAttribute('hidden')).toBe(false);
    expect(b.live()).toBe('Added Short answer as item 1.');
  });

  it('inserts after the selected card, and layout items get only id, type, label and text', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'First'), shortText('q_bbbbbbbb', 'Second')]});

    b.card('q_aaaaaaaa').focus();
    paletteButton('section').click();

    const ids = b.ids();
    expect(ids[0]).toBe('q_aaaaaaaa');
    expect(ids[2]).toBe('q_bbbbbbbb');
    expect(b.items()[1]).toEqual({id: ids[1], type: 'section', label: 'Untitled section', text: ''});
    expect(document.querySelector('[data-df-insert-hint]')?.textContent).toContain('after item 2 (Untitled section)');
  });

  it('links new identity questions to the member profile on sign-in forms only', () => {
    const b = mountBuilder({accessMode: 'login_required'});
    paletteButton('email').click();
    expect(b.items()[0]).toMatchObject({label: 'Email', source: 'member_profile', account: {profile_field: 'email'}});

    (document.getElementById('id_access_mode') as HTMLSelectElement).value = 'public';
    paletteButton('first_name').click();
    expect(b.items()[1]).toMatchObject({source: 'user_input', account: {profile_field: null}});
  });

  it('generates options with stable ids for choice questions', () => {
    const b = mountBuilder();
    paletteButton('single_choice').click();
    const options = (b.items()[0].config as {options: Array<{id: string; label: string}>}).options;
    expect(options).toEqual([{id: expect.stringMatching(/^opt_[0-9a-f]{6}$/), label: 'Option 1'}]);
  });
});

describe('editing a question', () => {
  it('writes typed text into the schema without rebuilding the card', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Old')]});
    b.action('q_aaaaaaaa', 'toggle').click();
    const label = b.control('q_aaaaaaaa', 'label');
    label.focus();

    typeInto(label, 'Project title');
    typeInto(b.control<HTMLTextAreaElement>('q_aaaaaaaa', 'help_text'), 'One line.');
    typeInto(b.control('q_aaaaaaaa', 'placeholder'), 'My project');
    typeInto(b.control('q_aaaaaaaa', 'error_message'), 'Please name it.');
    b.control('q_aaaaaaaa', 'required').focus();
    choose(b.control('q_aaaaaaaa', 'required'), true);

    expect(b.items()[0]).toMatchObject({label: 'Project title', help_text: 'One line.', placeholder: 'My project',
      error_message: 'Please name it.', required: true});
    expect(b.card('q_aaaaaaaa').querySelector('[data-df-title-for]')?.textContent).toBe('Project title');
    expect(b.card('q_aaaaaaaa').querySelector('[data-df-flags-for]')?.textContent).toBe('Required');
    // The checkbox rebuilt its card; focus came back to the (new) checkbox.
    expect(document.activeElement).toBe(b.control('q_aaaaaaaa', 'required'));
    expect(b.control<HTMLInputElement>('q_aaaaaaaa', 'required').checked).toBe(true);
  });

  it('sets a default answer and clears it with "No default"', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Name')]});
    b.action('q_aaaaaaaa', 'toggle').click();
    typeInto(b.control('q_aaaaaaaa', 'default'), 'Anonymous');
    expect(b.items()[0].default).toBe('Anonymous');
    typeInto(b.control('q_aaaaaaaa', 'default'), '');
    expect(b.items()[0].default).toBeNull();
  });

  it('changes the answer type, keeping the wording and resetting settings', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'How many?', {required: true, default: 'x'})]});
    b.action('q_aaaaaaaa', 'toggle').click();

    choose(b.control<HTMLSelectElement>('q_aaaaaaaa', 'type'), 'number');

    expect(b.items()[0]).toMatchObject({id: 'q_aaaaaaaa', type: 'number', label: 'How many?', required: true, default: null,
      config: {integer_only: false}});
    expect(b.card('q_aaaaaaaa').querySelector('.df-type-badge')?.textContent).toBe('Number');
  });

  it('keeps Enter in a builder field from submitting the admin form', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Name')]});
    b.action('q_aaaaaaaa', 'toggle').click();
    const label = b.control('q_aaaaaaaa', 'label');

    expect(press(label, 'Enter').defaultPrevented).toBe(true);
    expect(label.getAttribute('form')).toBe('df-builder-detached-controls');
    expect(label.form).toBeNull();
    expect(label.hasAttribute('name')).toBe(false);
  });
});

describe('duplicating and deleting', () => {
  it('duplicates right after the original with a new id that is never handed out again', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Team name', {required: true})]});

    b.action('q_aaaaaaaa', 'duplicate').click();

    const [original, copy] = b.items();
    expect(copy.id).toMatch(ID);
    expect(copy.id).not.toBe(original.id);
    expect({...copy, id: original.id}).toEqual(original);
    expect(document.activeElement).toBe(b.control(copy.id, 'label'));
    expect(b.live()).toBe('Duplicated item 1 as item 2.');

    const seen = new Set([original.id, copy.id]);
    b.action(copy.id, 'delete').click();
    b.action(copy.id, 'delete-confirm').click();
    for (let round = 0; round < 20; round += 1) {
      b.action('q_aaaaaaaa', 'duplicate').click();
      const added = b.items()[1].id;
      expect(seen.has(added)).toBe(false);
      seen.add(added);
      b.action(added, 'delete').click();
      b.action(added, 'delete-confirm').click();
    }
  });

  it('asks before deleting; Cancel and Escape keep the item', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Keep me'), shortText('q_bbbbbbbb', 'Next')]});

    b.action('q_aaaaaaaa', 'delete').click();
    expect(b.card('q_aaaaaaaa').querySelector('.df-card__confirm')?.textContent).toContain('Delete \u201cKeep me\u201d?');
    expect(document.activeElement).toBe(b.action('q_aaaaaaaa', 'delete-cancel'));
    b.action('q_aaaaaaaa', 'delete-cancel').click();
    expect(b.card('q_aaaaaaaa').querySelector('.df-card__confirm')).toBeNull();
    expect(document.activeElement).toBe(b.action('q_aaaaaaaa', 'delete'));

    b.action('q_aaaaaaaa', 'delete').click();
    press(document.activeElement as Element, 'Escape');
    expect(b.card('q_aaaaaaaa').querySelector('.df-card__confirm')).toBeNull();
    expect(b.ids()).toEqual(['q_aaaaaaaa', 'q_bbbbbbbb']);

    // Only one confirmation is open at a time.
    b.action('q_aaaaaaaa', 'delete').click();
    b.action('q_bbbbbbbb', 'delete').click();
    expect(document.querySelectorAll('.df-card__confirm')).toHaveLength(1);
    expect(b.card('q_bbbbbbbb').querySelector('.df-card__confirm')).not.toBeNull();
  });

  it('deletes after confirmation and moves focus to the next card', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Gone'), shortText('q_bbbbbbbb', 'Stays')]});

    b.action('q_aaaaaaaa', 'delete').click();
    b.action('q_aaaaaaaa', 'delete-confirm').click();

    expect(b.items().map((item) => item.id)).toEqual(['q_bbbbbbbb']);
    expect(document.activeElement).toBe(b.card('q_bbbbbbbb'));
    expect(b.live()).toBe('Deleted \u201cGone\u201d.');
  });
});
