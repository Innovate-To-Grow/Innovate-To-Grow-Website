import {describe, expect, it} from 'vitest';
import {
  encodeAnswers,
  encodeDraftAnswers,
  encodeValue,
  normalizePhone,
  usPhoneDigits,
} from '@/features/forms/components/state/model/encode';
import {layout, memberContext, profileQuestion, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};

describe('phone numbers', () => {
  it.each([
    ['(209) 555-0100', '2095550100'],
    ['+1 209.555.0100', '2095550100'],
    ['12095550100', '2095550100'],
    ['209555010', null],
    ['209-555-01x0', null],
    ['22095550100', null],
  ])('reads %s as %s', (typed, digits) => {
    expect(usPhoneDigits(typed)).toBe(digits);
  });

  it('keeps an unreadable number as typed', () => {
    expect(normalizePhone(' 555 ')).toBe('555');
    expect(normalizePhone('209 555 0100')).toBe('2095550100');
  });
});

describe('answer encoding', () => {
  const member = memberContext();

  it('encodes account answers as references and expectations', () => {
    expect(encodeValue(profileQuestion('e', 'email', 'email'), {contact_id: 'e1'}, member)).toEqual({contact_id: 'e1'});
    expect(encodeValue(profileQuestion('e', 'phone', 'phone'), {contact_id: ''}, member)).toEqual({contact_id: null});
    expect(encodeValue(profileQuestion('e', 'phone', 'phone'), 'p1', member)).toEqual({contact_id: null});
    expect(encodeValue(profileQuestion('o', 'organization', 'organization'), null, member)).toEqual({expected: 'UC Merced'});
    expect(encodeValue(profileQuestion('n', 'full_name', 'full_name'), null, member)).toEqual({
      expected: {first: 'Ada', middle: '', last: 'Lovelace'},
    });
  });

  it('includes fresh contact proofs only where requested and never in saved progress', () => {
    const verification = {mode: 'required' as const, accept_account_verified: false};
    const items = [
      profileQuestion('mail', 'email', 'email', {verification}),
      profileQuestion('phone', 'phone', 'phone', {verification}),
      profileQuestion('existing', 'email', 'email', {verification: verified}),
    ];
    const mail = {contact_id: 'e1', challenge_id: 'mc', verification_token: 'secret'};
    const phone = {contact_id: 'p1', challenge_id: 'pc'};
    const answers = {mail, phone, existing: mail};
    expect(encodeAnswers(items, answers, member)).toEqual({mail, phone, existing: {contact_id: 'e1'}});
    expect(encodeDraftAnswers(items, answers, member)).toEqual({
      mail: {contact_id: 'e1'}, phone: {contact_id: 'p1'}, existing: {contact_id: 'e1'},
    });
  });

  it('encodes verified values with their proofs', () => {
    const phone = question('p', 'phone', {verification: verified});
    expect(encodeValue(phone, {value: '(209) 555-0100', challenge_id: 'c', verification_token: 't'}, null)).toEqual({
      value: '2095550100',
      challenge_id: 'c',
      verification_token: 't',
    });
    expect(encodeValue(question('m', 'email', {verification: verified}), {value: ' a@b.co '}, null)).toEqual({value: 'a@b.co'});
    expect(encodeValue(phone, {value: ' '}, null)).toBeNull();
    expect(encodeValue(phone, 'x', null)).toBeNull();
  });

  it('encodes each user answer type, null when unanswered', () => {
    const cases: Array<[ReturnType<typeof question>, unknown, unknown]> = [
      [question('a', 'file_upload'), ['u1'], ['u1']],
      [question('a', 'checkboxes'), [], null],
      [question('a', 'full_name'), {first: ' Ada ', middle: 'K', last: 'L'}, {first: 'Ada', middle: 'K', last: 'L'}],
      [question('a', 'full_name', {config: {show_middle: false}}), {first: 'A', middle: 'K', last: 'L'}, {first: 'A', middle: '', last: 'L'}],
      [question('a', 'full_name'), {first: ' ', middle: '', last: ''}, null],
      [question('a', 'full_name'), 'Ada', null],
      [question('a', 'yes_no'), false, false],
      [question('a', 'yes_no'), null, null],
      [question('a', 'consent'), true, true],
      [question('a', 'consent'), false, null],
      [question('a', 'rating'), 4, 4],
      [question('a', 'linear_scale'), null, null],
      [question('a', 'number'), ' 2.50 ', 2.5],
      [question('a', 'number'), '1e999', '1e999'],
      [question('a', 'number'), '', null],
      [question('a', 'phone'), '209-555-0100', '2095550100'],
      [question('a', 'phone'), '', null],
      [question('a', 'short_text'), '  hi ', 'hi'],
      [question('a', 'url'), '   ', null],
    ];
    for (const [item, value, expected] of cases) expect(encodeValue(item, value as never, null)).toEqual(expected);
  });

  it('encodes every question of a form and skips layout items', () => {
    const items = [layout('s', 'section'), question('a', 'short_text'), question('b', 'yes_no')];
    expect(encodeAnswers(items, {a: 'x'}, null)).toEqual({a: 'x', b: null});
  });

  it('saves progress without verification proofs or the account values on display', () => {
    const items = [
      question('a', 'short_text'),
      question('m', 'email', {verification: verified}),
      question('p', 'phone', {verification: verified}),
      profileQuestion('o', 'organization', 'organization'),
      profileQuestion('n', 'full_name', 'full_name'),
      profileQuestion('e', 'email', 'email'),
    ];
    const answers = {
      a: 'x',
      m: {value: ' a@b.co ', challenge_id: 'c1', verification_token: 'secret'},
      p: {value: ''},
      o: null,
      n: null,
      e: {contact_id: 'e2'},
    };
    const draft = encodeDraftAnswers(items, answers, member);
    expect(draft).toEqual({a: 'x', m: {value: 'a@b.co'}, p: null, e: {contact_id: 'e2'}});
    expect(JSON.stringify(draft)).not.toMatch(/c1|secret|UC Merced|Lovelace/);
  });
});
