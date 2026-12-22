import {describe, expect, it} from 'vitest';
import {nationalInputMaxLength, parsePhoneInputToNationalDigits} from '@/lib/format/phoneInput';

describe('phone input maxLength', () => {
  it.each(['+1 209 555 0123', '+1 (209) 555-0123', '+1-209-555-0123'])('fits pasted %s', (text) => {
    expect(text.length).toBeLessThanOrEqual(nationalInputMaxLength());
    expect(parsePhoneInputToNationalDigits(text)).toBe('2095550123');
  });
});
