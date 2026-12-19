import {describe, expect, it} from 'vitest';
import {emailError, fullNameError, phoneError, textError, urlError} from '@/features/forms/components/state/rules/textRules';
import {question} from '../../fixtures/formFixtures';

describe('text rules (mirroring the server)', () => {
  it.each([
    ['letters', 'Ada Lovelace', null],
    ['letters', "O'Brien", 'Use letters and spaces only.'],
    ['digits', '0123', null],
    ['digits', '12a', 'Use digits (0-9) only.'],
    ['alphanumeric', 'Room 101', null],
    ['alphanumeric', 'Room-101', 'Use letters, digits and spaces only.'],
    ['no_spaces', 'abc', null],
    ['no_spaces', 'a b', 'Do not use spaces.'],
  ] as const)('applies the %s pattern to %s', (pattern, value, expected) => {
    expect(textError(question('q', 'short_text', {config: {pattern}}), value)).toBe(expected);
  });

  it('checks configured and default lengths', () => {
    const item = question('q', 'short_text', {config: {min_length: 3, max_length: 5}});
    expect(textError(item, 'ab')).toBe('Enter at least 3 characters.');
    expect(textError(item, 'abcdef')).toBe('Enter no more than 5 characters.');
    expect(textError(item, ' abc ')).toBeNull();
    expect(textError(question('q', 'organization'), 'x'.repeat(256))).toBe('Enter no more than 255 characters.');
    expect(textError(question('q', 'paragraph'), 'x'.repeat(5000))).toBeNull();
  });

  it('validates email format and allowed domains, subdomains included', () => {
    const item = question('q', 'email', {config: {allowed_domains: ['UCMerced.edu', 'uc.edu']}});
    expect(emailError(item, 'ada@ucmerced.edu')).toBeNull();
    expect(emailError(item, 'ada@cs.ucmerced.edu')).toBeNull();
    expect(emailError(item, 'ada@notucmerced.edu')).toBe('Use an email address ending in @ucmerced.edu, @uc.edu.');
    expect(emailError(question('q', 'email'), 'not-an-email')).toBe('Enter a valid email address.');
    expect(textError(question('q', 'email'), `${'a'.repeat(250)}@x.co`)).toBe('Enter a valid email address.');
    expect(textError(question('q', 'email'), 'a@b.co')).toBeNull();
  });

  it('validates US phone numbers', () => {
    expect(phoneError('(209) 555-0100')).toBeNull();
    expect(phoneError('+1 209 555 0100')).toBeNull();
    expect(phoneError('209-555-CALL')).toBe('Enter a US phone number using digits only.');
    expect(textError(question('q', 'phone'), '555-0100')).toBe('Enter a 10-digit US phone number.');
  });

  it('validates web addresses like the server, adding https when no scheme is given', () => {
    expect(urlError('https://example.org/path')).toBeNull();
    expect(urlError('example.org/page')).toBeNull();
    expect(urlError('example.org:8080')).toBeNull();
    expect(urlError('http://localhost:3000')).toBeNull();
    expect(urlError('mailto:a@b.co')).toBe('Enter a valid web address starting with http:// or https://.');
    expect(urlError('https://exa mple.org')).toBe('Enter a valid web address starting with http:// or https://.');
    expect(urlError('nodot')).toBe('Enter a valid web address starting with http:// or https://.');
    expect(urlError('https://[::1')).toBe('Enter a valid web address starting with http:// or https://.');
    expect(textError(question('q', 'url'), `https://x.org/${'a'.repeat(2000)}`)).toBe('Use a web address of at most 2000 characters.');
  });

  it('requires first and last names, and a middle name when configured', () => {
    const item = question('q', 'full_name', {config: {require_middle: true}});
    expect(fullNameError(item, {first: 'Ada', middle: '', last: ''})).toBe('Enter both a first name and a last name.');
    expect(fullNameError(item, {first: 'Ada', middle: '', last: 'L'})).toBe('Enter a middle name.');
    expect(fullNameError(item, {first: 'Ada', middle: 'K', last: 'L'})).toBeNull();
    const noMiddle = question('q', 'full_name', {config: {show_middle: false, require_middle: true}});
    expect(fullNameError(noMiddle, {first: 'Ada', middle: 'x'.repeat(300), last: 'L'})).toBeNull();
    expect(fullNameError(item, {first: 'x'.repeat(151), middle: 'K', last: 'L'})).toBe(
      'Each part of the name must be at most 150 characters.',
    );
    expect(fullNameError(item, {first: 'A', middle: 'x'.repeat(256), last: 'L'})).toBe(
      'Each part of the name must be at most 255 characters.',
    );
  });
});
