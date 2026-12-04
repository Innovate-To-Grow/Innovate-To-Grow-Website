// Regression: a phone-only account can sign in with phone + password and set a
// password through SMS verification from the account page; and an account with a
// verified phone can remove its primary email (the verified phone keeps it safe).
import {test, expect} from '../../helpers/fixtures';
import {
  mockProfileEndpoint,
  profileResponse,
  seedAuthenticatedSession,
} from '../../helpers';
import {json, PHONE, PHONE_E164} from './phonePasswordFixtures';

test('account with a verified phone can remove its primary email', {tag: '@core'}, async ({page}) => {
  await seedAuthenticatedSession(page, {
    user: {email: 'primary@example.com', phone: PHONE_E164, member_uuid: 'm-mixed'},
    mockProfile: false,
    mockDashboardSideEffects: false,
  });

  // A mutable profile that flips to phone-only after the primary email is deleted.
  const profileRef = {
    current: profileResponse({
      email: 'primary@example.com',
      primary_email_id: 'pe-1',
      email_verified: true,
      first_name: 'Pat',
      last_name: 'Mixed',
    }),
  };
  await mockProfileEndpoint(page, profileRef);
  await page.route('**/event/my-tickets/', (route) => route.fulfill(json([])));
  await page.route('**/event/registration-events/', (route) => route.fulfill(json([])));
  await page.route('**/event/registration-options/**', (route) => route.fulfill(json({detail: 'none'}, 404)));
  await page.route('**/authn/account-emails/', (route) => route.fulfill(json({emails: ['primary@example.com']})));
  await page.route('**/authn/contact-emails/', (route) => route.fulfill(json([]))); // list excludes the primary
  await page.route('**/projects/past-shares/mine/', (route) => route.fulfill(json([])));
  await page.route('**/authn/contact-phones/', (route) =>
    route.fulfill(json([{id: 'p-1', phone_number: PHONE, region: '1-US', region_display: 'United States', subscribe: false, verified: true, created_at: '2026-01-01T00:00:00Z'}])),
  );
  await page.route('**/authn/contact-emails/pe-1/', async (route) => {
    if (route.request().method() === 'DELETE') {
      profileRef.current = {...profileRef.current, email: '', primary_email_id: null, email_verified: false};
      await route.fulfill({status: 204});
      return;
    }
    await route.fulfill({status: 405});
  });

  page.on('dialog', (dialog) => dialog.accept()); // accept the window.confirm()

  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  const primaryCard = page.locator('.email-center-card').filter({hasText: 'primary@example.com'});
  await expect(primaryCard).toBeVisible();

  await primaryCard.getByRole('button', {name: 'Remove'}).click();
  await expect(page.getByText('Email removed.')).toBeVisible();
});

test('profile image upload via file input', async ({page}) => {
  const {patchPayloads} = await seedAuthenticatedSession(page, {
    profile: {first_name: 'Ada', last_name: 'Lovelace'},
  });

  await page.goto('/account', {waitUntil: 'domcontentloaded'});
  // The input is visually hidden behind its "Change photo" label, so it is attached but never "visible".
  const fileInput = page.locator('#profile-image-upload');
  await expect(fileInput).toBeAttached();

  // A file that is not an image is refused before anything is sent.
  await fileInput.setInputFiles({name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('not an image')});
  await expect(page.getByText('Please select an image file.')).toBeVisible();
  expect(patchPayloads).toHaveLength(0);

  // A 1x1 PNG is uploaded as the multipart profile_image field.
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
    'base64',
  );
  await fileInput.setInputFiles({name: 'avatar.png', mimeType: 'image/png', buffer: png});
  await expect.poll(() => patchPayloads.length).toBe(1);
  expect(String((patchPayloads[0] as {raw?: string}).raw)).toContain('name="profile_image"; filename="avatar.png"');
  await expect(page.getByText('Please select an image file.')).toHaveCount(0);
});
