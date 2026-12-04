// /account deep features: EmailCenter, PhoneCenter, PasswordSection,
// DeleteAccountSection and TicketsSection.
import type {Page} from '@playwright/test';
import {test, expect} from '../../helpers/fixtures';
import {
  contactEmail,
  contactPhone,
  mockAccountDeleteFlow,
  mockAccountEmails,
  mockContactEmailsCRUD,
  mockContactPhonesCRUD,
  mockMyTickets,
  mockPasswordChangeFlow,
  mockPublicKey,
  myTicket,
  seedAuthenticatedSession,
} from '../../helpers';

// These flows ask `window.confirm` first; Playwright dismisses dialogs by default, which cancels the action.
const acceptConfirm = (page: Page, messages: string[]) =>
  page.on('dialog', (dialog) => {
    messages.push(dialog.message());
    void dialog.accept();
  });

// -- EmailCenter -----------------------------------------------------------

test('EmailCenter: add a contact email', async ({page}) => {
  await seedAuthenticatedSession(page);
  const {created} = await mockContactEmailsCRUD(page);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  await page.getByRole('button', {name: /add email/i}).click();
  await page.locator('#add-contact-email').fill('work@example.com');
  await page.getByRole('button', {name: /add & send verification/i}).click();
  await expect.poll(() => created.length).toBeGreaterThan(0);
  expect((created[0] as Record<string, unknown>).email_address).toBe('work@example.com');
});

test('EmailCenter: delete a contact email', async ({page}) => {
  await seedAuthenticatedSession(page);
  const {deleted} = await mockContactEmailsCRUD(page, {
    initial: [contactEmail({id: 'cemail-to-delete', email_address: 'old@example.com'})],
  });
  const dialogs: string[] = [];
  acceptConfirm(page, dialogs);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  const card = page.locator('.email-center-card').filter({hasText: 'old@example.com'});
  await card.getByRole('button', {name: 'Remove'}).click();
  await expect.poll(() => deleted).toEqual(['cemail-to-delete']);
  expect(dialogs).toEqual(['Are you sure you want to remove this email?']);
  await expect(card).toHaveCount(0);
});

test('EmailCenter: set primary email', async ({page}) => {
  await seedAuthenticatedSession(page);
  const {primaryPayloads} = await mockContactEmailsCRUD(page, {
    initial: [contactEmail({id: 'cemail-1', email_address: 'new-primary@example.com', verified: true})],
  });
  const dialogs: string[] = [];
  acceptConfirm(page, dialogs);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  const card = page.locator('.email-center-card').filter({hasText: 'new-primary@example.com'});
  await card.getByRole('button', {name: 'Make Primary'}).click();
  await expect.poll(() => primaryPayloads).toEqual([{id: 'cemail-1'}]);
  expect(dialogs[0]).toContain('Make new-primary@example.com your primary email?');
});

// -- PhoneCenter -----------------------------------------------------------

test('PhoneCenter: add a contact phone', async ({page}) => {
  await seedAuthenticatedSession(page, {profile: {first_name: 'Ada', last_name: 'Lovelace'}});
  const {created} = await mockContactPhonesCRUD(page);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  await page.getByRole('button', {name: 'Add Phone', exact: true}).click();
  // The input is a 10-digit US national number; the terms checkbox is
  // required before the form can submit (PhoneAddForm.tsx).
  await page.locator('#add-phone-number').fill('2065551234');
  await page.locator('#add-phone-terms').check();
  await page.getByRole('button', {name: 'Add & Send Code'}).click();
  await expect.poll(() => created.length).toBeGreaterThan(0);
});

test('PhoneCenter: delete a contact phone', async ({page}) => {
  await seedAuthenticatedSession(page);
  const {deleted} = await mockContactPhonesCRUD(page, {
    initial: [contactPhone({id: 'cphone-to-delete', phone_number: '+12065559999'})],
  });
  const dialogs: string[] = [];
  acceptConfirm(page, dialogs);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  const card = page.locator('.email-center-card').filter({hasText: '(206) 555-9999'});
  await card.getByRole('button', {name: 'Remove'}).click();
  await expect.poll(() => deleted).toEqual(['cphone-to-delete']);
  expect(dialogs).toEqual(['Are you sure you want to remove this phone number?']);
  await expect(card).toHaveCount(0);
});

// -- PasswordSection -------------------------------------------------------

test('PasswordSection: change password flow', async ({page}) => {
  await seedAuthenticatedSession(page);
  await mockPublicKey(page);
  const {requestPayloads, verifyPayloads, confirmPayloads} = await mockPasswordChangeFlow(page);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  await page.getByRole('button', {name: 'Send Code'}).click();
  await expect.poll(() => requestPayloads.length).toBe(1);

  await page.getByRole('textbox', {name: '6-digit verification code'}).fill('123456');
  await page.getByRole('button', {name: 'Verify Code'}).click();
  await expect.poll(() => verifyPayloads.length).toBe(1);
  expect(verifyPayloads[0]).toMatchObject({code: '123456'});

  await page.locator('#account-new-password').fill('NewP@ssw0rd!');
  await page.locator('#account-confirm-password').fill('NewP@ssw0rd!');
  await page.getByRole('button', {name: 'Change Password'}).click();
  await expect.poll(() => confirmPayloads.length).toBe(1);
  const confirm = confirmPayloads[0] as Record<string, unknown>;
  expect(confirm).toMatchObject({verification_token: 'change-token-e2e', key_id: 'e2e-key'});
  // The password only leaves the browser encrypted.
  expect(JSON.stringify(confirm)).not.toContain('NewP@ssw0rd!');
});

// -- DeleteAccountSection --------------------------------------------------

test('DeleteAccountSection: delete account flow', async ({page}) => {
  await seedAuthenticatedSession(page);
  await mockAccountDeleteFlow(page);
  await mockAccountEmails(page, ['member@example.com']);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  const deleteBtn = page.getByRole('button', {name: /delete account/i});
  await expect(deleteBtn).toBeVisible();
  await deleteBtn.click();
  await expect(page.locator('.account-danger-content')).toBeVisible();
});

// -- TicketsSection --------------------------------------------------------

test('TicketsSection: renders tickets from API', async ({page}) => {
  await seedAuthenticatedSession(page);
  await mockMyTickets(page, [
    myTicket({
      id: 'ticket-1',
      ticket_code: 'ITG-E2E-001',
      event: {id: 'ev-1', name: 'Spring Showcase', slug: 'spring-showcase', date: '2099-05-01T18:00:00Z', location: 'Main Hall', description: ''},
    }),
  ]);
  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  await expect(page.locator('.account-page')).toContainText('ITG-E2E-001');
});
