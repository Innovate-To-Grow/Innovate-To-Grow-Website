// A signed-in member's side of a login-required form: `/dynamic-forms/<slug>/me/`, the member's own contacts
// (verify, add) and the account step-up + verified profile update. State is kept so a re-read of `/me/` after an
// account change returns the changed account, as the server would.
import type {Page} from '@playwright/test';
import type {FormMemberContext} from '../../../../src/features/forms/api';
import {profileResponse} from '../../../helpers';
import {json} from '../../../mocks/json';
import {GOOD_CODE} from './formMocks';

export interface AccountMock {
  context: FormMemberContext;
  meReads: number;
  createdEmails: Array<Record<string, unknown>>;
  verifiedContacts: string[];
  stepUpRequests: Array<Record<string, unknown>>;
  stepUpChecks: Array<Record<string, unknown>>;
  profileUpdates: Array<Record<string, unknown>>;
}

const wrongCode = () => json({detail: 'That code is not correct. Check it and try again.', code: 'verification_invalid'}, 400);

async function mockContacts(page: Page, mock: AccountMock): Promise<void> {
  await page.route('**/authn/contact-emails/', async (route) => {
    if (route.request().method() !== 'POST') return route.fulfill(json(mock.context.emails ?? []));
    const body = route.request().postDataJSON() as Record<string, unknown>;
    mock.createdEmails.push(body);
    const id = `email-new-${mock.createdEmails.length}`;
    const address = String(body.email_address);
    mock.context.emails = [
      ...(mock.context.emails ?? []),
      {id, address, type: body.email_type === 'other' ? 'other' : 'secondary', is_primary: false, verified: false},
    ];
    return route.fulfill(json({
      id, email_address: address, email_type: body.email_type, subscribe: body.subscribe, verified: false,
      created_at: '2026-12-01T00:00:00Z',
    }, 201));
  });
  await page.route(/\/authn\/contact-(emails|phones)\/[^/]+\/(request-verification|verify-code)\/$/, async (route) => {
    const parts = new URL(route.request().url()).pathname.split('/').filter(Boolean);
    const [kind, id, action] = parts.slice(-3);
    if (action === 'request-verification') {
      return route.fulfill(json({message: 'Verification code sent.', challenge_id: `contact-challenge-${id}`}));
    }
    const body = route.request().postDataJSON() as {code?: string};
    if (body.code !== GOOD_CODE) return route.fulfill(wrongCode());
    mock.verifiedContacts.push(id);
    if (kind === 'contact-emails') {
      mock.context.emails = (mock.context.emails ?? []).map((email) => (email.id === id ? {...email, verified: true} : email));
    } else {
      mock.context.phones = (mock.context.phones ?? []).map((phone) => (phone.id === id ? {...phone, verified: true} : phone));
    }
    return route.fulfill(json({id, verified: true}));
  });
}

async function mockStepUp(page: Page, mock: AccountMock): Promise<void> {
  await page.route('**/authn/profile/step-up/request-code/', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    mock.stepUpRequests.push(body);
    const channel = mock.context.trusted_channels.find((option) => option.contact_id === body.contact_id);
    return route.fulfill(json({
      detail: 'Verification code sent.',
      challenge_id: `step-up-${mock.stepUpRequests.length}`,
      channel: body.contact_kind === 'phone' ? 'sms' : 'email',
      destination: channel?.masked ?? '',
    }));
  });
  await page.route('**/authn/profile/step-up/verify-code/', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    mock.stepUpChecks.push(body);
    if (body.code !== GOOD_CODE) return route.fulfill(wrongCode());
    return route.fulfill(json({detail: 'Confirmed.', grant: 'grant-e2e', expires_at: new Date(Date.now() + 600_000).toISOString()}));
  });
  await page.route('**/authn/profile/verified-update/', async (route) => {
    const body = route.request().postDataJSON() as {changes: Record<string, string>};
    mock.profileUpdates.push(body);
    const {title, ...names} = body.changes;
    mock.context.profile = {...mock.context.profile, ...names, ...(title === undefined ? {} : {job_title: title})};
    const profile = mock.context.profile;
    return route.fulfill(json(profileResponse({
      member_uuid: 'member-e2e', email: 'ada@ucmerced.edu', first_name: profile.first_name ?? '',
      middle_name: profile.middle_name ?? '', last_name: profile.last_name ?? '', organization: profile.organization ?? '',
      title: profile.job_title ?? '',
    })));
  });
}

/** Mocks the member context of `slug` and every account endpoint its questions may call. */
export async function mockMemberAccount(page: Page, slug: string, context: FormMemberContext): Promise<AccountMock> {
  const mock: AccountMock = {
    context: structuredClone(context),
    meReads: 0,
    createdEmails: [],
    verifiedContacts: [],
    stepUpRequests: [],
    stepUpChecks: [],
    profileUpdates: [],
  };
  await page.route(`**/dynamic-forms/${slug}/me/`, async (route) => {
    mock.meReads += 1;
    await route.fulfill(json(mock.context));
  });
  await mockContacts(page, mock);
  await mockStepUp(page, mock);
  return mock;
}
