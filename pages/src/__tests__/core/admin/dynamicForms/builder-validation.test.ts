/// <reference types="node" />
// Dynamic form builder: client checks mirroring the server, per-card badges, the summary, and server errors.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {choice, choose, mountBuilder, paletteButton, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

const errorsOf = (b: ReturnType<typeof mountBuilder>, id: string) =>
  [...b.card(id).querySelectorAll('[data-df-errors-for] li')].map((node) => node.textContent);
const badge = (b: ReturnType<typeof mountBuilder>, id: string) => b.card(id).querySelector('[data-df-badge-for]') as HTMLElement;
const summary = () => document.querySelector('[data-df-summary]') as HTMLElement;

describe('client validation', () => {
  it('requires question text, with a badge on the card and an entry in the summary', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Fine'), shortText('q_bbbbbbbb', 'Title')]});
    expect(summary().hidden).toBe(true);
    b.action('q_bbbbbbbb', 'toggle').click();
    b.control('q_bbbbbbbb', 'label').focus();

    typeInto(b.control('q_bbbbbbbb', 'label'), '   ');

    expect(errorsOf(b, 'q_bbbbbbbb')).toEqual(['Add the question text.']);
    expect(badge(b, 'q_bbbbbbbb').hidden).toBe(false);
    expect(badge(b, 'q_bbbbbbbb').textContent).toBe('1 issue');
    expect(badge(b, 'q_aaaaaaaa').hidden).toBe(true);
    expect(summary().hidden).toBe(false);
    expect(summary().querySelector('.df-summary__title')?.textContent).toBe('1 issue to fix');
    expect(summary().querySelector('button')?.textContent).toBe('Item 2 \u00b7 (No question text): Add the question text.');
    expect(document.activeElement).toBe(b.control('q_bbbbbbbb', 'label'));

    typeInto(b.control('q_bbbbbbbb', 'label'), 'Title again');
    expect(errorsOf(b, 'q_bbbbbbbb')).toEqual([]);
    expect(summary().hidden).toBe(true);
  });

  it('checks options: at least one, labelled, unique', () => {
    const b = mountBuilder({items: [choice('q_cccccccc', 'Pick', [['opt_aaaaaa', 'Yes'], ['opt_bbbbbb', 'yes ']])]});
    expect(errorsOf(b, 'q_cccccccc')).toEqual(['Options: The option "yes" is listed more than once.']);

    b.action('q_cccccccc', 'toggle').click();
    typeInto(b.control('q_cccccccc', 'option|opt_bbbbbb'), '');
    expect(errorsOf(b, 'q_cccccccc')).toEqual(['Options: Every option needs a label.']);
    b.action('q_cccccccc', 'option-remove|opt_bbbbbb').click();
    b.action('q_cccccccc', 'option-remove|opt_aaaaaa').click();
    expect(errorsOf(b, 'q_cccccccc')).toEqual(['Options: Add at least one option.']);
  });

  it('checks ranges and cross-field rules like the server', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Name', {config: {min_length: 50, max_length: 10}}),
      shortText('q_nnnnnnnn', 'Count', {type: 'number', config: {min: 1.5, integer_only: true}}),
      shortText('q_tttttttt', 'Slot', {type: 'time', config: {min_time: '17:00', max_time: '09:00'}}),
      choice('q_kkkkkkkk', 'Tracks', [['opt_aaaaaa', 'A']], {type: 'checkboxes', config: {options: [{id: 'opt_aaaaaa', label: 'A'}], max_selections: 3}}),
      shortText('q_mmmmmmmm', 'Long', {config: {max_length: 900}})]});

    expect(errorsOf(b, 'q_aaaaaaaa')).toEqual(['Minimum length cannot be greater than maximum length.']);
    expect(errorsOf(b, 'q_nnnnnnnn')).toEqual(['Minimum and maximum must be whole numbers when only whole numbers are accepted.']);
    expect(errorsOf(b, 'q_tttttttt')).toEqual(['The earliest allowed value cannot be after the latest allowed value.']);
    expect(errorsOf(b, 'q_kkkkkkkk')).toEqual(['Selection limits cannot be greater than the number of options.']);
    expect(errorsOf(b, 'q_mmmmmmmm')).toEqual(['Maximum length must be a whole number between 1 and 500.']);
  });

  it('requires the consent statement and layout texts the registry marks required', () => {
    const b = mountBuilder();
    paletteButton('consent').click();
    paletteButton('heading').click();
    paletteButton('description').click();
    const [consent, heading, description] = b.items().map((item) => item.id);

    expect(errorsOf(b, consent)).toEqual(['Statement is required.']);
    expect(errorsOf(b, heading)).toEqual([]);
    expect(errorsOf(b, description)).toEqual(['Add some text.']);
    typeInto(b.control(heading, 'label'), '');
    expect(errorsOf(b, heading)).toEqual(['Add a title.']);
    typeInto(b.control<HTMLTextAreaElement>(consent, 'config-statement'), 'I agree.');
    expect(errorsOf(b, consent)).toEqual([]);
  });

  it('flags member-profile questions on public forms and follows the access mode input', () => {
    const b = mountBuilder({accessMode: 'login_required', items: [shortText('q_eeeeeeee', 'Email', {
      type: 'email', config: {}, source: 'member_profile', account: {profile_field: 'email', allow_inline_edit: true}})]});
    expect(errorsOf(b, 'q_eeeeeeee')).toEqual([]);

    choose(document.getElementById('id_access_mode') as HTMLSelectElement, 'public');
    expect(errorsOf(b, 'q_eeeeeeee')).toEqual(['Account-linked fields need Login Required or Restricted access.']);
    choose(document.getElementById('id_access_mode') as HTMLSelectElement, 'restricted');
    expect(errorsOf(b, 'q_eeeeeeee')).toEqual([]);
  });
});

describe('server errors', () => {
  const errors = {
    q_aaaaaaaa: ['This id belonged to a different kind of question in a published version.'],
    __all__: ['The form changed since you opened it.'],
    submission_limit: ['Choose a required, verified email question.'],
    q_gone0000: ['Stale error of a question deleted before the save.'],
  };

  it('shows errors on the matching card (opened) and form-level ones in the summary', () => {
    const b = mountBuilder({errors, items: [shortText('q_aaaaaaaa', 'Email'), shortText('q_bbbbbbbb', 'Other')]});

    expect(errorsOf(b, 'q_aaaaaaaa')).toEqual(['This id belonged to a different kind of question in a published version.']);
    expect(b.card('q_aaaaaaaa').querySelector('.df-error--server')).not.toBeNull();
    expect(b.card('q_aaaaaaaa').classList.contains('is-expanded')).toBe(true);
    expect(b.card('q_bbbbbbbb').classList.contains('is-expanded')).toBe(false);
    const entries = [...summary().querySelectorAll('li')].map((node) => node.textContent);
    expect(entries).toEqual([
      'The form changed since you opened it.',
      'Submission limit: Choose a required, verified email question.',
      'q_gone0000: Stale error of a question deleted before the save.',
      'Item 1 \u00b7 Email: This id belonged to a different kind of question in a published version.',
    ]);
  });

  it('drops a card\u2019s server errors once it is edited, and the summary button opens and focuses the card', () => {
    const b = mountBuilder({errors, items: [shortText('q_bbbbbbbb', 'Other'), shortText('q_aaaaaaaa', 'Email')]});
    b.action('q_aaaaaaaa', 'toggle').click();
    expect(b.card('q_aaaaaaaa').classList.contains('is-expanded')).toBe(false);

    (summary().querySelector('[data-df-action="goto"]') as HTMLButtonElement).click();
    expect(b.card('q_aaaaaaaa').classList.contains('is-expanded')).toBe(true);
    expect(document.activeElement).toBe(b.card('q_aaaaaaaa'));

    typeInto(b.control('q_aaaaaaaa', 'label'), 'Contact email');
    expect(errorsOf(b, 'q_aaaaaaaa')).toEqual([]);
    expect(summary().textContent).toContain('The form changed since you opened it.');
  });

  it('reports a schema it cannot read', () => {
    mountBuilder({rawSchema: '{not json'});
    expect(summary().textContent).toContain('The saved questions could not be read.');
  });
});

describe('plain text and published questions, like the server', () => {
  it('refuses markup, script links and control characters in texts, options and settings', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Hi <b>there</b>', {help_text: 'See javascript:alert(1)'}),
      choice('q_cccccccc', 'Pick', [['opt_aaaaaa', '<i>A</i>']]), {id: 'q_hhhhhhhh', type: 'heading', label: 'Bad\u0007title', text: ''},
      shortText('q_kkkkkkkk', 'Agree', {type: 'consent', config: {statement: 'I agree <script>', link_url: 'javascript:alert(1)'}}),
      shortText('q_llllllll', 'Rules', {type: 'consent', config: {statement: 'I agree.', link_url: '//evil.example/x'}})]});

    expect(errorsOf(b, 'q_aaaaaaaa')).toEqual(['Question: HTML is not allowed here; use plain text.',
      'Help text: Script links (javascript:) are not allowed.']);
    expect(errorsOf(b, 'q_cccccccc')).toEqual(['Options: HTML is not allowed here; use plain text.']);
    expect(errorsOf(b, 'q_hhhhhhhh')).toEqual(['Title: Remove control characters from this text.']);
    expect(errorsOf(b, 'q_kkkkkkkk')).toEqual(['Statement: HTML is not allowed here; use plain text.',
      'Link URL: Script links (javascript:) are not allowed.']);
    expect(errorsOf(b, 'q_llllllll')).toEqual(['Link URL must be a path on this site (starting with a single /) or an https:// URL.']);
  });

  it('lists only compatible answer types for a question of a published version', () => {
    const b = mountBuilder({config: {reservedIds: ['q_cccccccc']},
      items: [choice('q_cccccccc', 'Pick', [['opt_aaaaaa', 'A']]), choice('q_dddddddd', 'New', [['opt_aaaaaa', 'A']])]});
    b.action('q_cccccccc', 'toggle').click();
    b.action('q_dddddddd', 'toggle').click();
    const types = (id: string) => [...b.control<HTMLSelectElement>(id, 'type').options].map((option) => option.value);

    expect(types('q_cccccccc')).toEqual(['single_choice', 'checkboxes']);
    expect(types('q_dddddddd')).toContain('short_text');
    expect(b.card('q_cccccccc').textContent).toContain('This question is in a published version');
    choose(b.control<HTMLSelectElement>('q_cccccccc', 'type'), 'checkboxes');
    expect(b.items()[0]).toMatchObject({id: 'q_cccccccc', type: 'checkboxes', config: {options: [{id: 'opt_aaaaaa', label: 'A'}]}});
    expect(b.ns.instance.store.changeType('q_cccccccc', 'short_text')).toBe(false);
  });

  it('marks and opens the Questions tab after a failed save, clearing the mark once fixed', () => {
    const b = mountBuilder({hash: '#df-tab-settings', errors: {q_aaaaaaaa: ['Use another type.']}, items: [shortText('q_aaaaaaaa', 'Email')]});
    const tab = document.querySelector('[data-df-tab="questions"]') as HTMLElement;
    expect(tab.getAttribute('aria-selected')).toBe('true');
    expect(window.location.hash).toBe('#df-tab-questions');
    expect(tab.classList.contains('df-tab-error')).toBe(true);
    expect(tab.textContent).toBe('Questions (has errors)');

    typeInto(b.control('q_aaaaaaaa', 'label'), 'Work email');
    expect(tab.classList.contains('df-tab-error')).toBe(false);
    expect(tab.textContent).toBe('Questions');
  });
});
