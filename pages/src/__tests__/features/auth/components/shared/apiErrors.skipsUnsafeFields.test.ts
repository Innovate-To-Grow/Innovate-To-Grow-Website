import {describe, expect, it} from 'vitest';

import {getAuthApiErrorMessage} from '@/features/auth/components/shared/apiErrors';

const failure = (data: Record<string, unknown>) => ({response: {status: 400, data}});

describe('getAuthApiErrorMessage with an unsafe field', () => {
  it('shows a later safe field when an earlier one is unsafe', () => {
    const unsafe = '<html><body>Server Error</body></html>';
    expect(getAuthApiErrorMessage(failure({detail: unsafe, email: ['Enter a valid email address.']}))).toBe(
      'Enter a valid email address.',
    );
  });

  it('keeps the generic message when nothing is safe', () => {
    expect(getAuthApiErrorMessage(failure({detail: '<html><body>Server Error</body></html>'}))).toBe(
      'An unexpected error occurred. Please try again.',
    );
  });
});
