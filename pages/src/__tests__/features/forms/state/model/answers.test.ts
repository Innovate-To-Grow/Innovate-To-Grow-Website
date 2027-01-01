import {describe, expect, it} from 'vitest';
import {
  decodeAnswers,
  decodeValue,
  defaultContactId,
  initialAnswers,
  clearedByUpdate,
  keepCompatibleAnswers,
} from '@/features/forms/components/state/model/answers';
import {layout, memberContext, options, profileQuestion, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};
const both = {keepProofs: true, keepFiles: true};
const none = {keepProofs: false, keepFiles: false};

describe('starting values', () => {
  it('uses defaults that fit the question, else empty values', () => {
    const items = [
      layout('s', 'section'),
      question('text', 'short_text', {default: 'Hi'}),
      question('blank', 'paragraph', {default: 4 as never}),
      question('files', 'file_upload'),
      question('boxes', 'checkboxes', {config: {options: options('A', 'B')}, default: ['o2', 'zz']}),
      question('boxes2', 'checkboxes', {default: 'o1'}),
      question('name', 'full_name'),
      question('yn', 'yes_no', {default: true}),
      question('yn2', 'yes_no', {default: 'yes'}),
      question('ok', 'consent', {default: true}),
      question('rate', 'rating', {default: 4}),
      question('scale', 'linear_scale', {default: 'x'}),
      question('num', 'number', {default: 2.5}),
      question('num2', 'number', {default: 'abc'}),
      question('one', 'single_choice', {config: {options: options('A')}, default: 'o1'}),
      question('drop', 'dropdown', {config: {options: options('A')}, default: 'o5'}),
      question('mail', 'email', {verification: verified}),
      profileQuestion('org', 'organization', 'organization'),
      profileQuestion('pmail', 'email', 'email'),
      profileQuestion('pphone', 'phone', 'phone'),
    ];
    expect(initialAnswers(items, memberContext())).toEqual({
      text: 'Hi',
      blank: '',
      files: [],
      boxes: ['o2'],
      boxes2: [],
      name: {first: '', middle: '', last: ''},
      yn: true,
      yn2: null,
      ok: false,
      rate: 4,
      scale: null,
      num: '2.5',
      num2: '',
      one: 'o1',
      drop: '',
      mail: {value: ''},
      org: null,
      pmail: {contact_id: 'e1'},
      pphone: {contact_id: 'p1'},
    });
  });

  it('has no default contact without a member', () => {
    expect(defaultContactId(profileQuestion('e', 'email', 'email'), null)).toBeNull();
    expect(defaultContactId(profileQuestion('p', 'phone', 'phone'), memberContext({phones: undefined}))).toBeNull();
  });
});

describe('decoding stored answers', () => {
  const member = memberContext();

  it('decodes account contacts the member still owns', () => {
    const item = profileQuestion('e', 'email', 'email');
    expect(decodeValue(item, {contact_id: 'e2'}, member, none)).toEqual({contact_id: 'e2'});
    expect(decodeValue(item, {contact_id: null}, member, none)).toEqual({contact_id: null});
    expect(decodeValue(item, {contact_id: 'other'}, member, none)).toBeUndefined();
    expect(decodeValue(item, 'e1', member, none)).toBeUndefined();
    expect(decodeValue(profileQuestion('p', 'phone', 'phone'), {contact_id: 'p1'}, null, none)).toBeUndefined();
    expect(decodeValue(profileQuestion('o', 'organization', 'organization'), {expected: 'X'}, member, none)).toBeUndefined();
  });

  it('keeps verification proofs only when asked', () => {
    const item = question('m', 'email', {verification: verified});
    const stored = {value: 'a@b.co', challenge_id: 'c1', verification_token: ''};
    expect(decodeValue(item, stored, null, both)).toEqual({value: 'a@b.co', challenge_id: 'c1'});
    expect(decodeValue(item, stored, null, none)).toEqual({value: 'a@b.co'});
    expect(decodeValue(item, 'a@b.co', null, none)).toEqual({value: 'a@b.co'});
    expect(decodeValue(item, 5 as never, null, none)).toEqual({value: ''});
  });

  it('decodes each answer type, dropping values that no longer fit', () => {
    const cases: Array<[ReturnType<typeof question>, unknown, unknown]> = [
      [question('f', 'file_upload'), ['u1', 2], ['u1']],
      [question('f', 'checkboxes', {config: {options: options('A')}}), ['o1', 'o9'], ['o1']],
      [question('f', 'checkboxes'), 'o1', undefined],
      [question('f', 'full_name'), {first: 'A', last: 'B'}, {first: 'A', middle: '', last: 'B'}],
      [question('f', 'full_name'), 'A B', undefined],
      [question('f', 'yes_no'), false, false],
      [question('f', 'consent'), 'yes', undefined],
      [question('f', 'rating'), 3, 3],
      [question('f', 'linear_scale'), '3', undefined],
      [question('f', 'number'), 7, '7'],
      [question('f', 'number'), '7.5', '7.5'],
      [question('f', 'number'), true, undefined],
      [question('f', 'dropdown', {config: {options: options('A')}}), 'o1', 'o1'],
      [question('f', 'single_choice', {config: {options: options('A')}}), 'o2', undefined],
      [question('f', 'url'), 'https://x.org', 'https://x.org'],
      [question('f', 'url'), 5, undefined],
    ];
    for (const [item, raw, expected] of cases) expect(decodeValue(item, raw as never, null, both)).toEqual(expected);
    expect(decodeValue(question('f', 'file_upload'), ['u1'], null, none)).toEqual([]);
    expect(decodeValue(question('f', 'short_text'), null, null, none)).toBe('');
  });

  it('distinguishes explicit clears from new questions, false and zero', () => {
    const choices = {options: options('A', 'B')};
    const items = [
      question('note', 'short_text', {default: 'Starter'}),
      question('tags', 'checkboxes', {config: choices, default: ['o1']}),
      question('pick', 'dropdown', {config: choices, default: 'o1'}),
      question('num', 'number', {default: 12}),
      question('score', 'rating', {default: 4}),
      question('flag', 'yes_no', {default: true}),
      question('zero', 'number', {default: 12}),
      question('no', 'yes_no', {default: true}),
      question('new', 'short_text', {default: 'New default'}),
    ];
    const saved = {note: null, tags: null, pick: null, num: null, score: null, flag: null, zero: 0, no: false};
    expect(decodeAnswers(items, saved, null, none)).toEqual({
      note: '', tags: [], pick: '', num: '', score: null, flag: null, zero: '0', no: false, new: 'New default',
    });
  });

  it('decodes over the starting values', () => {
    const items = [question('a', 'short_text', {default: 'start'}), question('b', 'short_text')];
    expect(decodeAnswers(items, {b: 'kept', c: 'ignored'}, null, none)).toEqual({a: 'start', b: 'kept'});
  });
});

describe('keeping answers across versions', () => {
  it('keeps answers whose id and type still exist', () => {
    const before = [question('a', 'short_text'), question('b', 'yes_no'), question('c', 'file_upload'), question('d', 'short_text')];
    const after = [question('a', 'short_text'), question('b', 'short_text'), question('c', 'file_upload'), question('e', 'short_text')];
    const answers = {a: 'kept', b: true, c: ['u1'], d: 'gone'};
    expect(keepCompatibleAnswers(before, after, answers, null)).toEqual({a: 'kept', b: '', c: [], e: ''});
  });

  it('keeps a typed contact whose question no longer needs verification, without its proof', () => {
    const before = [question('m', 'email', {verification: verified}), question('p', 'phone', {verification: verified})];
    const after = [question('m', 'email'), question('p', 'phone')];
    const answers = {m: {value: 'a@b.co', challenge_id: 'c1', verification_token: 't'}, p: {value: 5 as never}};
    expect(keepCompatibleAnswers(before, after, answers, null)).toEqual({m: 'a@b.co', p: ''});
    expect(decodeValue(question('m', 'email'), 'a@b.co', null, none)).toBe('a@b.co');
  });
});

describe('clearedByUpdate', () => {
  it('names kept questions that lose files or a verification, and nothing else', () => {
    const before = [
      question('f', 'file_upload', {label: 'Files'}),
      question('e', 'file_upload', {label: 'Empty'}),
      question('m', 'email', {label: 'Email', verification: verified}),
      question('t', 'email', {label: 'Typed', verification: verified}),
      question('n', 'email', {label: 'No longer', verification: verified}),
      question('g', 'file_upload', {label: 'Gone'}),
      question('x', 'file_upload', {label: 'Retyped'}),
    ];
    const after = [
      question('f', 'file_upload', {label: ' '}),
      question('e', 'file_upload', {label: 'Empty'}),
      question('m', 'email', {label: 'Work email', verification: verified}),
      question('t', 'email', {label: 'Typed', verification: verified}),
      question('n', 'email', {label: 'No longer'}),
      question('x', 'short_text', {label: 'Retyped'}),
    ];
    const answers = {
      f: ['u1', 'pending:k2'],
      e: [],
      m: {value: 'a@b.co', verification_token: 't'},
      t: {value: 'a@b.co'},
      n: {value: 'a@b.co', challenge_id: 'c'},
      g: ['u2'],
      x: ['u3'],
    };
    expect(clearedByUpdate(before, after, answers)).toEqual(['Untitled question', 'Work email']);
  });
});
