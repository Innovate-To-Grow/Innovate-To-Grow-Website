import {expect, test} from '@playwright/test';

import {
  fillProposal,
  formInstances,
  formPages,
  openFormPage,
  proposalAnswers,
  runMarker,
  submitProposal,
} from './formsLiveFixtures';

// LIVE backend, no API mocking: a guest answers the seeded Dynamic Form (manage.py seed_admin_e2e) where CMS pages
// place it, uploads a PDF and submits. @core runs it on the desktop engines and every phone/tablet project. Each test
// is self-contained (its own answers and file), so the projects and the live admin spec can run it in parallel.
test.describe('Dynamic Form respondent (live backend)', {tag: '@core'}, () => {
  test('a guest submits the form placed on a CMS page, with a PDF upload', async ({page}) => {
    const answers = proposalAnswers(runMarker('guest-a'), 'Research');

    await openFormPage(page, formPages.a.route, 1);
    const form = formInstances(page).first();
    await fillProposal(form, answers);
    await submitProposal(form);

    await expect(form.getByLabel(/^Project title/)).toHaveCount(0);
  });

  test('a guest submits through the second instance of a repeated block', async ({page}) => {
    const answers = proposalAnswers(runMarker('guest-b'), 'Industry');

    await openFormPage(page, formPages.b.route, 2);
    const [first, second] = [formInstances(page).nth(0), formInstances(page).nth(1)];
    await fillProposal(second, answers);
    await submitProposal(second);

    // Only the instance that was used shows its confirmation; the first one is still an empty form.
    await expect(first.getByRole('button', {name: 'Submit', exact: true})).toBeVisible();
    await expect(first.getByLabel(/^Project title/)).toHaveValue('');
  });

  test('a required answer missing is reported next to the question and nothing is submitted', async ({page}) => {
    await openFormPage(page, formPages.a.route, 1);
    const form = formInstances(page).first();
    await form.getByRole('checkbox', {name: 'I agree'}).check();
    await form.getByRole('button', {name: 'Submit', exact: true}).click();

    await expect(form.locator('.dynamic-form-question--error')).toContainText('Project title');
    await expect(form.getByRole('button', {name: 'Submit', exact: true})).toBeVisible();
  });
});
