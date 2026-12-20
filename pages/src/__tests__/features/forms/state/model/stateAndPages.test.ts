import {describe, expect, it} from 'vitest';
import {formatFormDateTime, normalizeDefinition} from '@/features/forms/components/state/model/definition';
import {createFormState, formReducer} from '@/features/forms/components/state/model/formState';
import {
  isLayoutItem,
  joinFullName,
  maxLengthOf,
  needsVerification,
  optionsOf,
  profileValue,
  scaleBounds,
} from '@/features/forms/components/state/model/items';
import {firstPageWith, groupPageItems, pageIndexById, splitPages} from '@/features/forms/components/state/model/pages';
import {layout, memberContext, profileQuestion, question} from '../../fixtures/formFixtures';

describe('form state reducer', () => {
  it('clears server errors of a changed answer and focuses notices', () => {
    let state = createFormState({a: ''}, 'key-1', null);
    state = formReducer(state, {type: 'submit_failure', message: null, fieldErrors: {a: ['Bad.'], b: ['Worse.']}});
    expect(state.focus).toEqual({target: 'summary', seq: 1});
    state = formReducer(state, {type: 'change', id: 'a', value: 'x'});
    expect(state.serverErrors).toEqual({b: ['Worse.']});
    state = formReducer(state, {type: 'change', id: 'c', value: 'y'});
    expect(state.serverErrors).toEqual({b: ['Worse.']});
    state = formReducer(state, {type: 'notice', notice: null});
    expect(state.focus?.seq).toBe(1);
    state = formReducer(state, {type: 'notice', notice: 'draft_saved'});
    expect(state.focus).toEqual({target: 'notice', seq: 2});
    state = formReducer(state, {type: 'load_answers', answers: {a: 'z'}, notice: null});
    expect(state.focus).toBeNull();
    expect(state.submissionKey).toBe('key-1');
    state = formReducer(state, {type: 'reset', answers: {}, submissionKey: 'key-2'});
    expect(state.submissionKey).toBe('key-2');
  });
});

describe('pages', () => {
  it('pairs adjacent short questions without splitting a contact pair or crossing a full-width item', () => {
    const items = [
      question('name', 'short_text'), question('mobile', 'phone'), question('notes', 'paragraph'),
      layout('section', 'section'), profileQuestion('who', 'full_name', 'full_name'),
      profileQuestion('mail', 'email', 'email'), profileQuestion('phone', 'phone', 'phone'),
      question('upload', 'file_upload'), question('consent', 'consent'),
      question('day', 'date'), question('time', 'time'), question('size', 'number'),
    ];
    const groups = groupPageItems(items);
    expect(groups.map((group) => group.items.map((item) => item.id))).toEqual([
      ['name', 'mobile'], ['notes'], ['section'], ['who'], ['mail', 'phone'],
      ['upload'], ['consent'], ['day', 'time', 'size'],
    ]);
  });

  it('splits at page breaks, dropping empty pages', () => {
    const items = [layout('p0', 'page_break'), question('a', 'short_text'), layout('p1', 'page_break'), layout('p2', 'page_break'), layout('s', 'section'), question('b', 'short_text')];
    const pages = splitPages(items);
    expect(pages.map((page) => page.map((item) => item.id))).toEqual([['a'], ['s', 'b']]);
    expect(pageIndexById(pages)).toEqual({a: 0, b: 1});
    expect(firstPageWith(['b', 'zz'], {a: 0, b: 1})).toBe(1);
    expect(firstPageWith(['zz'], {a: 0})).toBeNull();
    expect(splitPages([layout('p', 'page_break')])).toEqual([[]]);
  });
});

describe('items', () => {
  it('reads item settings defensively', () => {
    expect(isLayoutItem(layout('d', 'divider'))).toBe(true);
    expect(isLayoutItem(question('q', 'short_text'))).toBe(false);
    expect(needsVerification(question('q', 'short_text', {verification: {mode: 'required', accept_account_verified: true}}))).toBe(false);
    expect(optionsOf(question('q', 'dropdown', {config: {options: [{id: 'a', label: 'A'}, null as never, {id: 3} as never]}}))).toEqual([{id: 'a', label: 'A'}]);
    expect(optionsOf(question('q', 'dropdown', {config: {options: 'x' as never}}))).toEqual([]);
    expect(scaleBounds(question('q', 'rating', {config: {max: 10}}))).toEqual({min: 1, max: 10});
    expect(scaleBounds(question('q', 'linear_scale', {config: {min: Number.NaN}}))).toEqual({min: 1, max: 5});
    expect(maxLengthOf(question('q', 'short_text', {config: {max_length: 20}}))).toBe(20);
    expect(['short_text', 'paragraph', 'last_name', 'full_name', 'url', 'email', 'job_title'].map((type) => maxLengthOf(question('q', type as never)))).toEqual([300, 5000, 150, 150, 2000, 254, 255]);
  });

  it('reads account values', () => {
    const member = memberContext();
    expect(profileValue(profileQuestion('q', 'first_name', 'first_name'), member)).toBe('Ada');
    expect(profileValue(profileQuestion('q', 'short_text', 'email'), member)).toBe('');
    expect(profileValue(profileQuestion('q', 'job_title', 'job_title'), null)).toBe('');
    expect(joinFullName({first: ' Ada ', middle: '', last: 'Lovelace'})).toBe('Ada Lovelace');
  });
});

describe('definition normalization', () => {
  it('fills defaults and drops malformed items', () => {
    const definition = normalizeDefinition({
      title: 'T',
      status: 'weird',
      access: {mode: 'restricted', allowed_email_domains: ['a.edu', 5]},
      version: {id: 'v', number: 'x'},
      items: [{id: 'q', type: 'short_text', config: 'bad', account: 'bad'}, {type: 'short_text'}, 'junk'],
      settings: {confirmation_type: 'redirect', submission_limit_mode: 'odd', submission_limit_field_id: ''},
    });
    expect(definition).toMatchObject({
      status: 'closed',
      access: {mode: 'restricted', requires_login: true, allowed_email_domains: ['a.edu']},
      version: {id: 'v', number: 0},
      settings: {confirmation_type: 'redirect', submission_limit_mode: 'multiple', submission_limit_field_id: null, edit_window_hours: 72},
      standalone_url: null,
      live_url: null,
    });
    expect(normalizeDefinition({live_url: '/apply#form'})?.live_url).toBe('/apply#form');
    expect(definition?.items).toHaveLength(1);
    expect(definition?.items[0]).toMatchObject({config: {}, source: 'user_input', required: false, default: null});
    expect(normalizeDefinition([])).toBeNull();
    expect(normalizeDefinition({access: {mode: 'public', requires_login: true}})?.access.requires_login).toBe(true);
  });

  it('formats times in the site time zone', () => {
    expect(formatFormDateTime('2027-07-04T16:00:00Z')).toBe('Sunday, July 4, 2027 at 9:00 AM PDT');
    expect(formatFormDateTime(null)).toBe('');
    expect(formatFormDateTime('nope')).toBe('');
  });
});
