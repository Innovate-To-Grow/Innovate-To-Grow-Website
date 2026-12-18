import {renderHook} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import {ACCOUNT_CHANGE_EVENT, notifyAccountChange, useAccountChangeListener} from '@/features/forms/components/extensions/accountSync';
import {useFormExtension} from '@/features/forms/components/extensions/extensionContext';
import {
  pendingWorkError,
  principalBoundResets,
  proofError,
  UNSAVED_ACCOUNT_EDIT,
} from '@/features/forms/components/extensions/extensionRules';
import {applyMemberPatch, mergePatches} from '@/features/forms/components/extensions/memberOverlay';
import {encodeValue} from '@/features/forms/components/state/model/encode';
import {layout, memberContext, profileQuestion, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};

describe('extension rules', () => {
  it('reports unfinished uploads and account edits first', () => {
    const files = question('f', 'file_upload');
    expect(pendingWorkError(files, ['u1', 'pending:upload-1'])).toBe('Wait for your files to finish uploading.');
    expect(pendingWorkError(files, ['failed:upload-2'])).toBe('Remove or retry the files that could not be uploaded.');
    expect(pendingWorkError(files, ['u1'])).toBeNull();
    expect(pendingWorkError(files, null)).toBeNull();
    const org = profileQuestion('o', 'short_text', 'organization');
    expect(pendingWorkError(org, UNSAVED_ACCOUNT_EDIT)).toBe('Save your change to your account with Verify & Save, or cancel it.');
    expect(pendingWorkError(org, null)).toBeNull();
    expect(pendingWorkError(question('t', 'short_text'), UNSAVED_ACCOUNT_EDIT)).toBeNull();
  });

  it('asks for a proof only where verification is required', () => {
    expect(proofError(question('e', 'email', {verification: verified}), {value: 'x@y.org'}, null)).toMatch(/Verify this email/);
    expect(proofError(question('e', 'email'), 'x@y.org', null)).toBeNull();
  });

  it("lists the previous visitor's answers to drop", () => {
    const items = [
      layout('h', 'heading'),
      question('e', 'email', {verification: verified}),
      question('p', 'phone', {verification: verified}),
      question('f', 'file_upload'),
      question('g', 'file_upload'),
      profileQuestion('o', 'short_text', 'organization'),
      profileQuestion('account', 'email', 'email', {verification: {mode: 'required', accept_account_verified: false}}),
      question('t', 'short_text'),
    ];
    const answers = {
      e: {value: 'x@y.org', challenge_id: 'c', verification_token: 't'}, p: {value: '2095550100'},
      f: ['u1'], g: [], o: UNSAVED_ACCOUNT_EDIT, t: 'kept',
      account: {contact_id: 'e1', challenge_id: 'new-code', verification_token: 'token'},
    };
    expect(principalBoundResets(items, answers)).toEqual([
      ['e', {value: 'x@y.org'}],
      ['f', []],
      ['o', null],
      ['account', {contact_id: null}],
    ]);
    expect(principalBoundResets([question('e', 'email', {verification: verified})], {e: {challenge_id: 'c'} as never})).toEqual([['e', {value: ''}]]);
  });

  it('never encodes an upload that is not finished', () => {
    expect(encodeValue(question('f', 'file_upload'), ['u1', 'pending:upload-1', 'failed:upload-2'], null)).toEqual(['u1']);
    expect(encodeValue(question('f', 'file_upload'), ['pending:upload-1'], null)).toBeNull();
    expect(encodeValue(question('f', 'file_upload'), null, null)).toBeNull();
  });
});

describe('member overlay', () => {
  it('applies added, verified and removed contacts and profile values', () => {
    const member = memberContext();
    const patch = mergePatches(
      {profile: {organization: 'New'}, emails: {added: [{id: 'e3', address: 'n@x.org', type: 'other', is_primary: false, verified: false}]}},
      {emails: {verified: ['e2', 'e3'], removed: ['e1']}, phones: {removed: ['p1']}},
    );
    const shown = applyMemberPatch(member, patch);
    expect(shown?.profile.organization).toBe('New');
    expect(shown?.emails?.map((email) => [email.id, email.verified])).toEqual([
      ['e2', true],
      ['e3', true],
    ]);
    expect(shown?.phones).toEqual([]);
    expect(applyMemberPatch(null, patch)).toBeNull();
    expect(applyMemberPatch(member, null)).toBe(member);
    expect(applyMemberPatch(memberContext({emails: undefined}), patch)?.emails).toBeUndefined();
    const again = applyMemberPatch(member, {emails: {added: [{id: 'e1', address: 'dup', type: 'primary', is_primary: true, verified: true}]}});
    expect(again?.emails).toHaveLength(2);
  });
});

describe('outside a form instance', () => {
  it('offers no-op account actions', async () => {
    const {result} = renderHook(() => useFormExtension());
    expect(result.current.available).toBe(false);
    await expect(result.current.refreshAccount()).resolves.toBeUndefined();
    expect(() => result.current.patchMember({profile: {organization: 'x'}})).not.toThrow();
  });
});

describe('account change events', () => {
  it('reloads every other instance, never the one that made the change', () => {
    const reload = vi.fn();
    const {unmount} = renderHook(() => useAccountChangeListener('a', reload));
    notifyAccountChange('a');
    expect(reload).not.toHaveBeenCalled();
    notifyAccountChange('b');
    window.dispatchEvent(new Event(ACCOUNT_CHANGE_EVENT));
    expect(reload).toHaveBeenCalledTimes(2);
    unmount();
    notifyAccountChange('c');
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
