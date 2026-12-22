// A signed-in member on a Login Required form: values filled from the account, choosing among the member's
// emails, verifying one inline, adding a new one (never subscribed), and editing the profile after a step-up
// code by email or SMS. Choosing and cancelling never touch the account.
import type {Page} from '@playwright/test';
import {test, expect} from '../../../helpers/fixtures';
import {mockCmsPage, seedAuthenticatedSession} from '../../../helpers';
import {mockMemberAccount} from '../support/accountMocks';
import {LOGIN_REQUIRED, formBlock, formDefinition, formPage, instanceSelector, memberContext, profileQuestion} from '../support/definitions';
import {GOOD_CODE, mockDynamicForm, recordApiWrites} from '../support/formMocks';

const memberForm = formDefinition({
  slug: 'member-form',
  title: 'Member survey',
  access: {...LOGIN_REQUIRED, allowed_email_domains: []},
  items: [
    profileQuestion('fullname', 'full_name', 'full_name', {
      label: 'Name',
      required: true,
      account: {profile_field: 'full_name', allow_inline_edit: true},
    }),
    profileQuestion('contact_email', 'email', 'email', {
      label: 'Contact email', required: true, account: {profile_field: 'email', allow_inline_edit: true},
    }),
    profileQuestion('contact_phone', 'phone', 'phone', {label: 'Contact phone'}),
  ],
});

async function openMemberForm(page: Page) {
  await seedAuthenticatedSession(page, {user: {member_uuid: 'member-e2e', email: 'ada@ucmerced.edu'}, mockDashboardSideEffects: false});
  const form = await mockDynamicForm(page, memberForm);
  const account = await mockMemberAccount(page, 'member-form', memberContext());
  await mockCmsPage(page, 'members', formPage('members', [formBlock('member-form', 0)]));
  await page.goto('/members', {waitUntil: 'domcontentloaded'});
  const root = page.locator(instanceSelector('member-form', 0));
  await expect(root.getByRole('textbox', {name: 'Name'})).toHaveValue('Ada Lovelace');
  return {form, account, root};
}

test('account contacts: choose, verify inline and add a new email address', {tag: '@core'}, async ({page}) => {
  const {form, account, root} = await openMemberForm(page);
  await expect(root.getByText('Automatically filled from your account.')).toBeVisible();
  const nameBox = await root.getByRole('textbox', {name: 'Name'}).boundingBox();
  const editBox = await root.getByRole('button', {name: 'Edit', exact: true}).boundingBox();
  expect(Math.abs(nameBox!.y - editBox!.y)).toBeLessThan(4);
  expect(editBox!.x).toBeGreaterThan(nameBox!.x + nameBox!.width);
  await expect(root.getByText('Choose an email address from your account.')).toBeVisible();
  await expect(root.getByRole('radio', {name: 'ada@ucmerced.edu Primary Verified'})).toBeChecked();
  await expect(root.getByRole('radio', {name: /^ada@example\.com .*Unverified$/})).toBeVisible();
  await expect(root.getByRole('radio', {name: /^ada@work\.example\.com .*Verified$/})).toBeVisible();
  await expect(root.getByRole('radio', {name: /^\(209\) 555-0111 .*Unverified$/})).toBeVisible();
  await expect(root.getByRole('button', {name: 'Add New Phone Number'})).toHaveCount(0);
  await expect(root.getByRole('button', {name: /^Verify \(209\)/})).toBeVisible();

  const reads = account.meReads;
  const accountRequests: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (path.includes('/authn/') || path.endsWith('/me/')) accountRequests.push(request.url());
  });
  await root.getByRole('radio', {name: /^ada@work\.example\.com /}).check();
  await expect(root.getByText('This email address is already verified.')).toBeVisible();
  await page.waitForTimeout(200);
  expect(accountRequests).toEqual([]);
  expect(account.meReads).toBe(reads);

  await root.getByRole('button', {name: 'Verify ada@example.com'}).click();
  await expect(root.getByText('Verification will also mark this email as verified in your account.')).toBeVisible();
  await root.getByRole('button', {name: 'Send code', exact: true}).click();
  await expect(root.getByText('We sent a code to ada@example.com.', {exact: false})).toBeVisible();
  await root.getByLabel('Verification code').fill(GOOD_CODE);
  await root.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(root.getByText('ada@example.com is now verified.')).toBeVisible();
  await expect(root.getByRole('radio', {name: /^ada@example\.com .*Verified$/})).toBeVisible();
  expect(account.verifiedContacts).toEqual(['email-personal']);

  await root.getByRole('button', {name: 'Add New Email Address'}).click();
  await expect(root.getByText('This email address will be added to your account.', {exact: false})).toBeVisible();
  await root.getByRole('textbox', {name: 'New email address'}).fill('ada.new@example.com');
  await root.getByRole('button', {name: 'Add & send code'}).click();
  await expect(root.getByText('We sent a code to ada.new@example.com.', {exact: false})).toBeVisible();
  expect(account.createdEmails).toEqual([expect.objectContaining({email_address: 'ada.new@example.com', subscribe: false, email_type: 'other'})]);
  await root.getByLabel('Verification code').fill(GOOD_CODE);
  await root.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(root.getByText('The new email address was verified and chosen.')).toBeVisible();
  await expect(root.getByRole('radio', {name: /^ada\.new@example\.com /})).toBeChecked();

  await root.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(root.locator('.dynamic-form-confirmation')).toBeVisible();
  expect(form.submissions[0].answers).toMatchObject({
    contact_email: {contact_id: 'email-new-1'},
    fullname: {expected: {first: 'Ada', middle: '', last: 'Lovelace'}},
  });
});

for (const channel of [
  {name: 'email', label: 'Email to a•••@ucmerced.edu', kind: 'email', id: 'email-primary', sent: 'a•••@ucmerced.edu'},
  {name: 'SMS', label: 'Text message to (•••) •••-0100', kind: 'phone', id: 'phone-main', sent: '(•••) •••-0100'},
]) {
  test(`inline profile edit is saved after a step-up code by ${channel.name}`, async ({page}) => {
    const {account, root} = await openMemberForm(page);
    await root.getByRole('button', {name: 'Edit', exact: true}).click();
    await expect(root.getByText("Saving will update your account immediately, even if you don't submit this form.")).toBeVisible();
    await root.getByRole('textbox', {name: 'First name'}).fill('Augusta');
    await root.getByRole('button', {name: 'Verify & Save'}).click();

    const dialog = root.getByRole('dialog', {name: "Confirm it's you"});
    await expect(dialog).toBeFocused();
    await dialog.getByRole('radio', {name: channel.label}).check();
    await dialog.getByRole('button', {name: 'Send code', exact: true}).click();
    await expect(dialog.getByText(`We sent a code to ${channel.sent}.`, {exact: false})).toBeVisible();
    expect(account.stepUpRequests).toEqual([expect.objectContaining({contact_kind: channel.kind, contact_id: channel.id})]);
    await dialog.getByLabel('Verification code').fill(GOOD_CODE);
    await dialog.getByRole('button', {name: 'Verify & Save'}).click();

    await expect(root.getByText('Your account information has been updated.')).toBeVisible();
    await expect(root.getByRole('textbox', {name: 'Name'})).toHaveValue('Augusta Lovelace');
    expect(account.stepUpChecks).toEqual([expect.objectContaining({contact_kind: channel.kind, contact_id: channel.id, code: GOOD_CODE})]);
    expect(account.profileUpdates).toEqual([{grant: 'grant-e2e', changes: {first_name: 'Augusta'}, expected: {first_name: 'Ada'}}]);
  });
}

test('cancelling an inline profile edit sends nothing', async ({page}) => {
  const {account, root} = await openMemberForm(page);
  const writes = recordApiWrites(page);
  await root.getByRole('button', {name: 'Edit', exact: true}).click();
  await root.getByRole('textbox', {name: 'First name'}).fill('Changed');
  // Keyboard activation (WebKit never focuses a button on a mouse click): focus returns to Edit.
  await root.getByRole('button', {name: 'Cancel', exact: true}).focus();
  await page.keyboard.press('Enter');
  await expect(root.getByRole('textbox', {name: 'Name'})).toHaveValue('Ada Lovelace');
  await expect(root.getByRole('button', {name: 'Edit', exact: true})).toBeFocused();

  await root.getByRole('button', {name: 'Edit', exact: true}).click();
  await root.getByRole('textbox', {name: 'First name'}).fill('Changed again');
  await root.getByRole('button', {name: 'Verify & Save'}).click();
  const dialog = root.getByRole('dialog', {name: "Confirm it's you"});
  await dialog.getByRole('button', {name: 'Cancel', exact: true}).click();
  await expect(dialog).toHaveCount(0);
  await root.getByRole('button', {name: 'Cancel', exact: true}).click();
  await expect(root.getByRole('textbox', {name: 'Name'})).toHaveValue('Ada Lovelace');
  await page.waitForTimeout(200);
  expect(writes).toEqual([]);
  expect(account.stepUpRequests).toEqual([]);
  expect(account.profileUpdates).toEqual([]);
});
