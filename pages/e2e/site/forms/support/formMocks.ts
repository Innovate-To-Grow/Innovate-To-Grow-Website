// `page.route` mocks for the public dynamic_forms API (`/api/dynamic-forms/<slug>/...`): the definition,
// submissions, uploads and form-scoped verification codes. Every request body is recorded for assertions.
import type {Page, Request} from '@playwright/test';
import type {FormDefinition, SubmitPayload} from '../../../../src/features/forms/api';
import {mockSendVerification} from '../../../helpers';
import {json} from '../../../mocks/json';
import {submitResult} from './definitions';

export const GOOD_CODE = '123456';

export interface MockedReply {
  status: number;
  body: unknown;
}

export interface FormMockOptions {
  /** The reply to the n-th submission (0-based); default 201 with `submitResult()`. */
  submit?: (payload: SubmitPayload, index: number) => MockedReply;
  /** Delay before a submission is answered, so a second click lands while the first is in flight. */
  submitDelayMs?: number;
  /** Held until resolved: uploads stay "in progress" until the spec releases them. */
  uploadGate?: Promise<void>;
}

export interface FormMock {
  submissions: SubmitPayload[];
  uploads: Array<{field_id: string; name: string}>;
  deletedUploads: string[];
  codeSends: Array<Record<string, unknown>>;
  codeChecks: Array<Record<string, unknown>>;
}

const MULTIPART_FIELD = (name: string) => new RegExp(`name="${name}"\\r\\n\\r\\n([^\\r]*)`);

function multipartSummary(request: Request): {field_id: string; name: string} {
  const text = request.postDataBuffer()?.toString('latin1') ?? '';
  return {
    field_id: MULTIPART_FIELD('field_id').exec(text)?.[1] ?? '',
    name: /filename="([^"]*)"/.exec(text)?.[1] ?? '',
  };
}

function verifyReply(body: Record<string, unknown>, kind: string): MockedReply {
  if (body.code !== GOOD_CODE) {
    return {status: 400, body: {detail: 'That code is not correct. Check it and try again.', code: 'verification_invalid'}};
  }
  const proof = kind === 'email' ? {verification_token: 'email-proof-e2e'} : {};
  return {status: 200, body: {verified: true, challenge_id: body.challenge_id, ...proof}};
}

/** Mocks `/dynamic-forms/<slug>/...` for one published form. */
export async function mockDynamicForm(
  page: Page,
  definition: FormDefinition,
  options: FormMockOptions = {},
): Promise<FormMock> {
  const mock: FormMock = {submissions: [], uploads: [], deletedUploads: [], codeSends: [], codeChecks: []};
  const base = `/dynamic-forms/${definition.slug}/`;
  const emailIds = new Set(definition.items.filter((item) => item.type === 'email').map((item) => item.id));
  let uploadCount = 0;
  await mockSendVerification(page);
  await page.route((url) => url.pathname.includes(base), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const rest = path.slice(path.indexOf(base) + base.length);
    const method = request.method();
    if (rest === '' && method === 'GET') {
      await route.fulfill(json(definition));
      return;
    }
    if (rest === 'responses/' && method === 'POST') {
      const payload = request.postDataJSON() as SubmitPayload;
      const index = mock.submissions.push(payload) - 1;
      if (options.submitDelayMs) await new Promise((resolve) => setTimeout(resolve, options.submitDelayMs));
      const reply = options.submit?.(payload, index) ?? {status: 201, body: submitResult()};
      await route.fulfill(json(reply.body, reply.status));
      return;
    }
    if (rest === 'session/' && method === 'POST') {
      await route.fulfill({status: 204});
      return;
    }
    if (rest === 'uploads/' && method === 'POST') {
      const summary = multipartSummary(request);
      mock.uploads.push(summary);
      uploadCount += 1;
      const id = `00000000-0000-4000-8000-${String(uploadCount).padStart(12, '0')}`;
      await options.uploadGate;
      await route.fulfill(json({
        id, name: summary.name, size: 1024, content_type: 'application/pdf',
        expires_at: '2026-12-31T00:00:00Z', scan_status: 'not_scanned',
      }, 201));
      return;
    }
    if (rest.startsWith('uploads/') && method === 'DELETE') {
      mock.deletedUploads.push(rest.split('/')[1] ?? '');
      await route.fulfill({status: 204});
      return;
    }
    if (rest === 'verification/send/' && method === 'POST') {
      const body = request.postDataJSON() as Record<string, unknown>;
      mock.codeSends.push(body);
      await route.fulfill(json({detail: 'Verification code sent.', challenge_id: `challenge-${mock.codeSends.length}`}));
      return;
    }
    if (rest === 'verification/verify/' && method === 'POST') {
      const body = request.postDataJSON() as Record<string, unknown>;
      mock.codeChecks.push(body);
      const reply = verifyReply(body, emailIds.has(String(body.field_id)) ? 'email' : 'phone');
      await route.fulfill(json(reply.body, reply.status));
      return;
    }
    await route.fallback();
  });
  return mock;
}

/**
 * Records every non-GET request the page (and its frames) sends to the API. The site-wide page-view beacon is
 * not part of any form and is left out.
 */
export function recordApiWrites(page: Page): string[] {
  const writes: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (request.method() === 'GET' || request.method() === 'OPTIONS') return;
    if (!url.pathname.startsWith('/api/') || url.pathname.includes('/analytics/')) return;
    writes.push(`${request.method()} ${url.pathname}`);
  });
  return writes;
}

/** No horizontal scrolling: the document is no wider than the viewport. */
export async function horizontalOverflow(page: Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}
