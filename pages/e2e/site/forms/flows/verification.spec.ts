// A guest verifies a typed email address with a form-scoped code (ALTCHA challenge mocked like every other
// verified send): wrong code, right code, editing clears the proof, a blank optional phone, and a server-side
// `verification_required` that keeps every other answer.
import type {Page} from '@playwright/test';
import {test, expect} from '../../../helpers/fixtures';
import {mockCmsPage} from '../../../helpers';
import {formBlock, formDefinition, formPage, instanceSelector, question, verifiedQuestion} from '../support/definitions';
import {GOOD_CODE, mockDynamicForm, type FormMockOptions} from '../support/formMocks';

const contactForm = formDefinition({
  slug: 'contact-us',
  title: 'Contact us',
  items: [
    question('name', 'short_text', {label: 'Your name', required: true}),
    verifiedQuestion('email', 'email', {label: 'Email address', required: true}),
    verifiedQuestion('phone', 'phone', {label: 'Mobile phone'}),
    question('message', 'paragraph', {label: 'Message'}),
  ],
});

async function openContactForm(page: Page, options: FormMockOptions = {}) {
  await mockCmsPage(page, 'contact-page', formPage('contact-page', [formBlock('contact-us', 0)]));
  const mock = await mockDynamicForm(page, contactForm, options);
  await page.goto('/contact-page', {waitUntil: 'domcontentloaded'});
  const form = page.locator(instanceSelector('contact-us', 0));
  await expect(form.getByRole('textbox', {name: 'Your name'})).toBeVisible();
  return {mock, form};
}

async function verifyEmail(form: ReturnType<Page['locator']>, address: string) {
  await form.getByRole('textbox', {name: 'Email address'}).fill(address);
  await form.getByRole('button', {name: 'Send code', exact: true}).first().click();
  await expect(form.getByText(`We sent a code to ${address}.`, {exact: false})).toBeVisible();
  await form.getByLabel('Verification code').fill(GOOD_CODE);
  await form.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(form.getByText('This email address is verified.')).toBeVisible();
}

test('a guest verifies an email address with a code; editing it asks for a new code', {tag: '@core'}, async ({page}) => {
  const {mock, form} = await openContactForm(page);
  await expect(form.getByText('Verify this email address with a code before you submit.')).toBeVisible();
  await expect(form.getByText('Optional. If you enter a phone number, verify it with a code.')).toBeVisible();
  await form.getByRole('textbox', {name: 'Your name'}).fill('Guest Visitor');
  await form.getByRole('textbox', {name: 'Email address'}).fill('guest@example.com');
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.locator('.dynamic-form-summary')).toContainText('Email address');
  expect(mock.submissions).toHaveLength(0);
  expect(mock.codeSends).toHaveLength(0);

  await form.getByRole('button', {name: 'Send code', exact: true}).first().click();
  await expect(form.getByText('We sent a code to guest@example.com.', {exact: false})).toBeVisible();
  await expect(form.getByText('Verify this email address with a code before you submit.')).toHaveCount(0);
  await expect(form.locator('.dynamic-form-summary')).toHaveCount(0);
  expect(mock.codeSends).toEqual([
    expect.objectContaining({
      version_id: 'version-contact-us-1',
      field_id: 'email',
      destination: 'guest@example.com',
      verification_challenge_id: expect.any(String),
      verification_payload: expect.any(String),
    }),
  ]);
  await form.getByLabel('Verification code').fill('111111');
  await form.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(form.getByText('That code is not correct. Check it and try again.')).toBeVisible();
  await form.getByLabel('Verification code').fill(GOOD_CODE);
  await form.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(form.getByText('This email address is verified.')).toBeVisible();

  await form.getByRole('textbox', {name: 'Email address'}).fill('guest.other@example.com');
  await expect(form.getByText('This email address is verified.')).toHaveCount(0);
  await expect(form.locator('[id$="-email-verification"]')).toHaveText('Verify this email address with a code before you submit.');
  await verifyEmail(form, 'guest.other@example.com');

  // The optional phone stays blank: no code is needed for it.
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.locator('.dynamic-form-confirmation')).toBeVisible();
  expect(mock.submissions).toHaveLength(1);
  const {answers} = mock.submissions[0];
  expect(answers.email).toEqual({value: 'guest.other@example.com', challenge_id: 'challenge-2', verification_token: 'email-proof-e2e'});
  expect(answers.phone ?? null).toBeNull();
  expect(mock.codeChecks.map((check) => check.code)).toEqual(['111111', GOOD_CODE, GOOD_CODE]);
});

test('a 409 verification_required keeps the other answers and points at the email question', async ({page}) => {
  const {mock, form} = await openContactForm(page, {
    submit: (_payload, index) =>
      index === 0
        ? {status: 409, body: {
            detail: 'Please verify your contact details again.',
            code: 'verification_required',
            field_errors: {email: ['The verification of this email address expired. Send a new code.']},
          }}
        : {status: 201, body: {id: 'r1', number: 1, submitted_at: '2026-12-01T00:00:00Z',
            confirmation: {type: 'message', message: 'Message received.', redirect_url: ''}, editable_until: null}},
  });
  await form.getByRole('textbox', {name: 'Your name'}).fill('Guest Visitor');
  await form.getByRole('textbox', {name: 'Message'}).fill('Hello there.');
  await verifyEmail(form, 'guest@example.com');
  await form.getByRole('button', {name: 'Submit', exact: true}).click();

  await expect(form.getByText('The verification of this email address expired. Send a new code.').first()).toBeVisible();
  await expect(form.getByRole('textbox', {name: 'Your name'})).toHaveValue('Guest Visitor');
  await expect(form.getByRole('textbox', {name: 'Message'})).toHaveValue('Hello there.');
  await expect(form.getByRole('textbox', {name: 'Email address'})).toHaveValue('guest@example.com');
  await expect(form.locator('.dynamic-form-confirmation')).toHaveCount(0);

  // A rejected proof must be replaced before another submission can leave the browser.
  await expect(form.getByText('This email address is verified.')).toHaveCount(0);
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  expect(mock.submissions).toHaveLength(1);
  await verifyEmail(form, 'guest@example.com');
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.getByText('Message received.')).toBeVisible();
  expect(mock.submissions).toHaveLength(2);
  expect(mock.submissions[1].answers.email).toMatchObject({challenge_id: 'challenge-2'});
  expect(mock.submissions[1].answers).toMatchObject({name: 'Guest Visitor', message: 'Hello there.'});
  expect(mock.submissions[1].submission_key).toBe(mock.submissions[0].submission_key);
});
