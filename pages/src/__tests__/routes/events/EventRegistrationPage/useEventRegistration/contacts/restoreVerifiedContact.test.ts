import {act, renderHook} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';

import {usePhoneVerification} from '@/routes/events/EventRegistrationPage/registration/verification/usePhoneVerification';
import {useSecondaryEmailVerification} from '@/routes/events/EventRegistrationPage/registration/verification/useSecondaryEmailVerification';

describe('restoring an already verified profile contact', () => {
  it('phone stays verified when the original number is typed back', () => {
    const {result} = renderHook(() => usePhoneVerification(vi.fn()));
    act(() => result.current.prefill({phone_number: '+12025550123', verified: true} as never));
    expect(result.current.verified).toBe(true);

    act(() => result.current.changePhone('202555012'));
    expect(result.current.verified).toBe(false);
    act(() => result.current.changePhone('2025550123'));
    expect(result.current.verified).toBe(true);
    expect(result.current.codeSent).toBe(true);
  });

  it('secondary email stays verified when the original address is typed back', () => {
    const {result} = renderHook(() => useSecondaryEmailVerification(vi.fn()));
    act(() =>
      result.current.prefill({member_secondary_email: {email_address: 'a@example.com', verified: true}} as never),
    );
    act(() => result.current.changeEmail('b@example.com'));
    expect(result.current.verified).toBe(false);
    act(() => result.current.changeEmail('A@example.com'));
    expect(result.current.verified).toBe(true);
  });
});
