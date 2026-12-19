import {afterEach, describe, expect, it, vi} from 'vitest';
import {
  accountValues,
  changesOf,
  contextKeyOf,
  draftProblem,
  editableParts,
  partsText,
  previewChannels,
  profileFromAccount,
  shownValue,
} from '@/features/forms/components/account/profile/profileFields';
import {dropStepUpGrant, GRANT_SAFETY_MS, keepStepUpGrant, readStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {memberContext, profileQuestion} from '../../fixtures/formFixtures';

const session = vi.hoisted(() => ({current: {generation: 'g1'} as {generation: string} | null}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  getStoredSession: () => session.current,
}));

const fullName = (config = {}) => profileQuestion('n', 'full_name', 'full_name', {config});

describe('profile fields', () => {
  it('edits the allowlisted account fields of a question', () => {
    expect(editableParts(fullName()).map((part) => [part.key, part.required])).toEqual([
      ['first_name', true],
      ['middle_name', false],
      ['last_name', true],
    ]);
    expect(editableParts(fullName({show_middle: false})).map((part) => part.key)).toEqual(['first_name', 'last_name']);
    expect(editableParts(fullName({require_middle: true}))[1].required).toBe(true);
    expect(editableParts(profileQuestion('t', 'short_text', 'job_title'))[0]).toMatchObject({key: 'title', label: 'Job title'});
    expect(editableParts(profileQuestion('f', 'short_text', 'first_name'))[0].key).toBe('first_name');
    expect(editableParts(profileQuestion('e', 'email', 'email'))).toEqual([]);
    expect(editableParts(profileQuestion('x', 'short_text', 'organization', {account: {profile_field: null, allow_inline_edit: true}}))).toEqual([]);
  });

  it('reads, compares and shows account values', () => {
    const parts = editableParts(fullName());
    const member = memberContext({profile: {first_name: ' Ada ', last_name: 'Lovelace'}});
    const values = accountValues(parts, member);
    expect(values).toEqual({first_name: 'Ada', middle_name: '', last_name: 'Lovelace'});
    expect(accountValues(parts, null)).toEqual({first_name: '', middle_name: '', last_name: ''});
    expect(shownValue(fullName(), member)).toBe('Ada Lovelace');
    expect(shownValue(profileQuestion('o', 'short_text', 'organization'), member)).toBe('');
    expect(partsText(parts, {first_name: 'Ada', last_name: ' '})).toBe('Ada');
    expect(changesOf(parts, {first_name: 'Ada ', middle_name: 'B', last_name: 'Lovelace'}, values)).toEqual({
      changes: {middle_name: 'B'},
      expected: {middle_name: ''},
      changed: true,
    });
    expect(changesOf(parts, {}, {}).changed).toBe(false);
    expect(contextKeyOf('title')).toBe('job_title');
    expect(contextKeyOf('organization')).toBe('organization');
    expect(profileFromAccount({first_name: 'Grace', last_name: 7}, editableParts(fullName({show_middle: false})))).toEqual({first_name: 'Grace', last_name: ''});
  });

  it('checks typed values before anything is sent', () => {
    const parts = editableParts(fullName());
    expect(draftProblem(parts, {first_name: 'Ada', last_name: 'L'})).toBeNull();
    expect(draftProblem(parts, {first_name: 'Ada'})).toBe('Enter your last name.');
    expect(draftProblem(parts, {first_name: 'x'.repeat(151), last_name: 'L'})).toBe('First name can be at most 150 characters.');
    expect(draftProblem(parts, {first_name: 'A\u0007da', last_name: 'L'})).toBe('First name cannot contain control characters.');
  });

  it("masks a preview's synthetic verified contacts as trusted channels", () => {
    expect(previewChannels(memberContext())).toEqual([
      {kind: 'email', contact_id: 'e1', masked: 'a•••@ucmerced.edu'},
      {kind: 'phone', contact_id: 'p1', masked: '(•••) •••-0100'},
    ]);
    expect(previewChannels(memberContext({emails: [{id: 'x', address: 'odd', type: 'primary', is_primary: true, verified: true}], phones: undefined}))).toEqual([
      {kind: 'email', contact_id: 'x', masked: '•••'},
    ]);
    expect(previewChannels(null)).toEqual([]);
  });
});

describe('step-up grant memory', () => {
  afterEach(() => {
    dropStepUpGrant();
    session.current = {generation: 'g1'};
  });

  it('keeps a grant for one member and sign-in until shortly before it expires', () => {
    const now = Date.parse('2026-12-18T12:00:00Z');
    keepStepUpGrant('m1', 'secret', '2026-12-18T12:10:00Z');
    expect(readStepUpGrant('m1', now)).toBe('secret');
    expect(readStepUpGrant(null, now)).toBeNull();
    expect(readStepUpGrant('m1', Date.parse('2026-12-18T12:10:00Z') - GRANT_SAFETY_MS)).toBeNull();
    expect(readStepUpGrant('m1', now)).toBeNull();
  });

  it('never hands a grant to another member or a later sign-in', () => {
    const now = Date.parse('2026-12-18T12:00:00Z');
    keepStepUpGrant('m1', 'secret', '2026-12-18T12:10:00Z');
    expect(readStepUpGrant('m2', now)).toBeNull();
    keepStepUpGrant('m1', 'secret', '2026-12-18T12:10:00Z');
    session.current = {generation: 'g2'};
    expect(readStepUpGrant('m1', now)).toBeNull();
    session.current = null;
    keepStepUpGrant('m1', 'secret', 'not a date');
    expect(readStepUpGrant('m1', now)).toBeNull();
  });
});
