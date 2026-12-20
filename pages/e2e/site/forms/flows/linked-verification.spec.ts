import {test, expect} from '../../../helpers/fixtures';
import {mockCmsPage, seedAuthenticatedSession} from '../../../helpers';
import {mockMemberAccount} from '../support/accountMocks';
import {LOGIN_REQUIRED, formBlock, formDefinition, formPage, instanceSelector, memberContext, profileQuestion} from '../support/definitions';
import {GOOD_CODE, mockDynamicForm} from '../support/formMocks';

test('saved contacts need fresh codes when the form disallows reuse, including on narrow pages', {tag: '@core'}, async ({page}) => {
  const slug = 'contact-check';
  const verification = {mode: 'required', accept_account_verified: false} as const;
  const definition = formDefinition({
    slug,
    title: 'Contact information',
    access: {...LOGIN_REQUIRED, allowed_email_domains: []},
    items: [
      profileQuestion('email', 'email', 'email', {label: 'Email', required: true, verification}),
      profileQuestion('phone', 'phone', 'phone', {label: 'Phone', required: true, verification}),
    ],
  });
  const address = 'research-project-applications-and-partnerships@engineering.example.com';
  await seedAuthenticatedSession(page, {user: {member_uuid: 'member-e2e', email: address}, mockDashboardSideEffects: false});
  const mock = await mockDynamicForm(page, definition);
  const account = memberContext();
  account.emails![0].address = address;
  await mockMemberAccount(page, slug, account);
  await mockCmsPage(page, slug, formPage(slug, [formBlock(slug, 0, {width: 'narrow'})]));
  await page.goto('/contact-check', {waitUntil: 'domcontentloaded'});
  const root = page.locator(instanceSelector(slug, 0));
  await expect(root.getByText(address, {exact: true})).toBeVisible();
  await expect(root.getByRole('button', {name: /Add New/})).toHaveCount(0);
  await expect(root.getByRole('button', {name: 'Verify ada@example.com'})).toBeVisible();
  const fits = () => root.evaluate((el) => el.scrollWidth <= el.clientWidth + 1);
  expect(await fits()).toBe(true);
  await root.getByRole('button', {name: 'Submit'}).click();
  await expect(root.locator('.dynamic-form-summary')).toContainText('Email');
  expect(mock.submissions).toHaveLength(0);
  expect(mock.codeSends).toHaveLength(0);

  for (const name of ['Email', 'Phone']) {
    const question = root.getByRole('group', {name: new RegExp(`^${name}`)});
    await question.getByRole('button', {name: 'Send code'}).click();
    const code = question.getByLabel('Verification code');
    await expect(code).toBeVisible();
    await expect(question.getByText(/This form requires a new code/)).toHaveCount(0);
    await expect(question.locator('.dynamic-form-error')).toHaveCount(0);
    await expect(code).toHaveAccessibleDescription(/We sent a code/);
    if (name === 'Email') {
      const summary = root.locator('.dynamic-form-summary');
      await expect(summary).not.toContainText('Email');
      await expect(summary).toContainText('Phone');
      await root.getByRole('button', {name: 'Submit'}).click();
      expect(mock.submissions).toHaveLength(0);
      await summary.getByRole('link', {name: 'Email: Enter the code and select Verify.'}).click();
      await expect(code).toBeFocused();
    }
    await code.fill(GOOD_CODE);
    expect(await fits()).toBe(true);
    await question.getByRole('button', {name: 'Verify', exact: true}).click();
    await expect(question.getByText(/is verified for this form/)).toBeVisible();
  }
  await root.getByRole('button', {name: 'Submit'}).click();
  await expect(root.locator('.dynamic-form-confirmation')).toBeVisible();
  expect(mock.submissions[0].answers).toEqual({
    email: {contact_id: 'email-primary', challenge_id: 'challenge-1', verification_token: 'email-proof-e2e'},
    phone: {contact_id: 'phone-main', challenge_id: 'challenge-2'},
  });
});
