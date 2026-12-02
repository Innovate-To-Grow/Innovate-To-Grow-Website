import {AxiosError, type AxiosResponse} from 'axios';
import {describe, expect, it} from 'vitest';

import {getRegistrationErrorMessage} from '@/routes/events/EventRegistrationPage/page/helpers';
import {VerificationFlowError} from '@/features/auth/verification/types';

const withBody = (status: number, data: unknown) =>
  new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, {status, data} as AxiosResponse);

describe('getRegistrationErrorMessage with non-JSON bodies', () => {
  it.each([
    ['Django HTML 500', '\n<!doctype html>\n<html><body><h1>Server Error (500)</h1></body></html>\n'],
    ['ALB HTML 502', '<html>\r\n<head><title>502 Bad Gateway</title></head></html>'],
    ['plain text 503', 'Service Unavailable'],
  ])('%s gives a sentence, not one character', (_name, body) => {
    const message = getRegistrationErrorMessage(withBody(502, body));
    expect(message.length).toBeGreaterThan(10);
    expect(message).not.toMatch(/<|doctype/);
  });

  it('keeps the message of a VerificationFlowError', () => {
    const err = new VerificationFlowError('The previous send request is still unresolved. Please wait.');
    expect(getRegistrationErrorMessage(err)).toBe('The previous send request is still unresolved. Please wait.');
  });
});
