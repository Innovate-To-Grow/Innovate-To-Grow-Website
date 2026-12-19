import {describe, expect, it} from 'vitest';
import {REQUIRED_MESSAGE, validateAnswers, validateQuestion} from '@/features/forms/components/state/rules/validate';
import {layout, memberContext, options, profileQuestion, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};

describe('question validation', () => {
  const member = memberContext();

  it('requires answers of every shape', () => {
    expect(validateQuestion(question('q', 'short_text', {required: true}), '  ', null)).toBe(REQUIRED_MESSAGE);
    expect(validateQuestion(question('q', 'checkboxes', {required: true}), [], null)).toBe(REQUIRED_MESSAGE);
    expect(validateQuestion(question('q', 'yes_no', {required: true}), null, null)).toBe(REQUIRED_MESSAGE);
    expect(validateQuestion(question('q', 'consent', {required: true}), false, null)).toBe('You must agree to continue.');
    expect(validateQuestion(question('q', 'full_name', {required: true}), {first: '', middle: ' ', last: ''}, null)).toBe(REQUIRED_MESSAGE);
    expect(validateQuestion(question('q', 'email', {required: true, verification: verified}), {value: ''}, null)).toBe(REQUIRED_MESSAGE);
    expect(validateQuestion(question('q', 'short_text'), '', null)).toBeNull();
  });

  it('uses the question error text instead of the built-in message', () => {
    expect(validateQuestion(question('q', 'short_text', {required: true, error_message: 'Tell us!'}), '', null)).toBe('Tell us!');
  });

  it('dispatches each type to its rule', () => {
    expect(validateQuestion(question('q', 'full_name'), {first: 'A', middle: '', last: ''}, null)).toBe(
      'Enter both a first name and a last name.',
    );
    expect(validateQuestion(question('q', 'number'), 'x', null)).toBe('Enter a number.');
    expect(validateQuestion(question('q', 'single_choice', {config: {options: options('A')}}), 'zz', null)).toBe(
      'Select one of the available options.',
    );
    expect(validateQuestion(question('q', 'checkboxes', {config: {options: options('A')}}), ['zz'], null)).toBe(
      'Select options from the list.',
    );
    expect(validateQuestion(question('q', 'rating'), 9, null)).toBe('Choose a rating from 1 to 5.');
    expect(validateQuestion(question('q', 'date'), '2027-13-01', null)).toBe('Enter a valid date.');
    expect(validateQuestion(question('q', 'file_upload'), ['a', 'b'], null)).toBe('Upload at most 1 file.');
    expect(validateQuestion(question('q', 'yes_no'), true, null)).toBeNull();
    expect(validateQuestion(question('q', 'consent'), true, null)).toBeNull();
    expect(validateQuestion(question('q', 'email', {verification: verified}), {value: 'bad'}, null)).toBe(
      'Enter a valid email address.',
    );
    expect(validateQuestion(question('q', 'url'), 'nodot', null)).toContain('valid web address');
  });

  it('checks account contacts', () => {
    const email = profileQuestion('e', 'email', 'email', {required: true});
    expect(validateQuestion(email, {contact_id: null}, member)).toBe('Choose an email address from your account.');
    expect(validateQuestion(email, {contact_id: 'gone'}, member)).toBe('Choose an email address from your account.');
    expect(validateQuestion(email, {contact_id: 'e2'}, member)).toBeNull();
    const mustVerify = profileQuestion('e', 'email', 'email', {verification: verified});
    expect(validateQuestion(mustVerify, {contact_id: 'e2'}, member)).toBe('This email address must be verified before you submit.');
    expect(validateQuestion(mustVerify, {contact_id: 'e1'}, member)).toBeNull();
    expect(validateQuestion(mustVerify, null, member)).toBeNull();
    const phone = profileQuestion('p', 'phone', 'phone', {required: true, verification: verified});
    expect(validateQuestion(phone, {contact_id: 'p1'}, memberContext({phones: undefined}))).toBe(
      'Choose a phone number from your account.',
    );
    expect(
      validateQuestion(phone, {contact_id: 'p2'}, memberContext({phones: [{id: 'p2', e164: '', display: '', verified: false, is_default: false}]})),
    ).toBe('This phone number must be verified before you submit.');
  });

  it('checks required account values', () => {
    const org = profileQuestion('o', 'organization', 'organization', {required: true});
    expect(validateQuestion(org, null, member)).toBeNull();
    expect(validateQuestion(org, null, memberContext({profile: {}}))).toBe(
      'Your account does not include this information yet. Add it to your account to continue.',
    );
    expect(validateQuestion(profileQuestion('o', 'job_title', 'job_title'), null, null)).toBeNull();
    expect(validateQuestion(profileQuestion('n', 'full_name', 'full_name', {required: true}), null, member)).toBeNull();
  });

  it('collects the errors of every question', () => {
    const items = [layout('s', 'section'), question('a', 'short_text', {required: true}), question('b', 'short_text')];
    expect(validateAnswers(items, {b: 'ok'}, null)).toEqual({a: REQUIRED_MESSAGE});
  });
});
