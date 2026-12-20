import {act, renderHook} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {
  contactRows,
  memberEmailOf,
  memberPhoneOf,
  selectedContactId,
} from '@/features/forms/components/account/contacts/contactList';
import {normalizeNewContact} from '@/features/forms/components/account/contacts/useAddContact';
import {checkContactCode, sendContactCode} from '@/features/forms/components/account/contacts/useContactVerify';
import {useStepUp} from '@/features/forms/components/account/profile/useStepUp';
import {useSecondsUntil} from '@/features/forms/components/verification/useSecondsUntil';
import {memberContext, profileQuestion} from '../../fixtures/formFixtures';

const auth = vi.hoisted(() => ({
  requestContactPhoneVerification: vi.fn(),
  verifyContactPhoneCode: vi.fn(),
  requestStepUpCode: vi.fn(),
  verifyStepUpCode: vi.fn(),
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  ...auth,
}));

describe('contact list helpers', () => {
  afterEach(() => vi.clearAllMocks());

  it('lists contacts with their type, status and eligibility', () => {
    const member = memberContext({
      emails: [{id: 'x', address: 'odd@x.org', type: 'unknown' as never, is_primary: false, verified: false}],
      phones: [
        {id: 'p1', e164: '+12095550100', display: '', verified: true, is_default: true},
        {id: 'p2', e164: '+442071234567', display: '+44 20 7123 4567', verified: true, is_default: false},
      ],
    });
    expect(contactRows(profileQuestion('e', 'email', 'email'), member)).toEqual([
      {id: 'x', text: 'odd@x.org', destination: 'odd@x.org', typeLabel: null, primary: false, verified: false, ineligible: null},
    ]);
    const phones = contactRows(profileQuestion('p', 'phone', 'phone'), member);
    expect(phones[0]).toMatchObject({text: '(209) 555-0100', primary: false, ineligible: null});
    expect(phones[1].ineligible).toBe('Only US phone numbers can be used.');
    expect(contactRows(profileQuestion('p', 'phone', 'phone'), null)).toEqual([]);
    expect(contactRows(profileQuestion('e', 'email', 'email'), memberContext({emails: undefined}))).toEqual([]);
  });

  it('reads the selected contact and converts created contacts', () => {
    expect(selectedContactId({contact_id: 'e1'})).toBe('e1');
    expect(selectedContactId({contact_id: ''})).toBeNull();
    expect(selectedContactId(['e1'])).toBeNull();
    expect(selectedContactId(null)).toBeNull();
    expect(memberEmailOf({id: 'e', email_address: 'a@b.org', email_type: 'primary', subscribe: false, verified: true, created_at: ''})).toEqual({
      id: 'e',
      address: 'a@b.org',
      type: 'primary',
      is_primary: true,
      verified: true,
    });
    expect(memberPhoneOf({id: 'p', phone_number: '+12095550123', region: '1-US', region_display: 'US', subscribe: false, verified: false, created_at: ''})).toEqual({
      id: 'p',
      e164: '+12095550123',
      display: '(209) 555-0123',
      verified: false,
      is_default: false,
    });
    expect(normalizeNewContact('email', ' A@B.org ')).toBe('a@b.org');
    expect(normalizeNewContact('phone', '+1 (209) 555-0123')).toBe('2095550123');
  });

  it('sends and checks phone codes with or without a challenge', async () => {
    auth.requestContactPhoneVerification.mockResolvedValue({message: 'sent'});
    await expect(sendContactCode('phone', 'p1')).resolves.toEqual({challengeId: null});
    await checkContactCode('phone', 'p1', '123456', null);
    expect(auth.verifyContactPhoneCode).toHaveBeenCalledWith('p1', '123456', undefined);
  });
});

describe('step-up without a usable channel', () => {
  it('sends nothing and never keeps a grant outside a signed-in instance', async () => {
    const onGrant = vi.fn();
    const none = renderHook(() => useStepUp({storeKey: 's', channels: [], onGrant}));
    expect(none.result.current.channel).toBeNull();
    await act(() => none.result.current.flow.sendCode());
    expect(auth.requestStepUpCode).not.toHaveBeenCalled();

    auth.requestStepUpCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1', channel: 'email', destination: ''});
    auth.verifyStepUpCode.mockResolvedValue({detail: 'ok', grant: 'g', expires_at: '2030-01-01T00:00:00Z'});
    const channels = [{kind: 'email' as const, contact_id: 'e1', masked: 'a•••@b.org'}];
    const one = renderHook(() => useStepUp({storeKey: 's', channels, onGrant}));
    await act(() => one.result.current.flow.sendCode());
    expect(one.result.current.flow.state.destination).toBe('a•••@b.org');
    act(() => one.result.current.choose('e1'));
    expect(one.result.current.flow.state.phase).toBe('idle');
    await act(() => one.result.current.flow.sendCode());
    act(() => one.result.current.flow.setCode('123456'));
    await act(() => one.result.current.flow.submit());
    expect(onGrant).toHaveBeenCalledWith('g');
  });
});

describe('useSecondsUntil', () => {
  it('is 0 without a deadline', () => {
    expect(renderHook(() => useSecondsUntil(null)).result.current).toBe(0);
  });
});
