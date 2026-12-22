import {expect, test, type Browser, type Page} from '@playwright/test';

import {
  fillProposal,
  formInstances,
  formPages,
  formSlug,
  formTitle,
  openFormPage,
  proposalAnswers,
  runMarker,
  submitProposal,
  type ProposalAnswers,
} from '../site/forms-live/formsLiveFixtures';
import {adminLogin, apiBaseUrl, expectLoggedInAdmin} from './adminFixtures';
import {
  confirmTypedIfRequired,
  csvRecords,
  formPkFromList,
  formsListUrl,
  readZip,
  responsesListUrl,
  saveAndReload,
} from './dynamicFormsFixtures';

// The live Dynamic Forms admin flow against the seeded form (manage.py seed_admin_e2e): list → builder (add, edit,
// keyboard reorder, live preview, save) → publish a new version → CMS page picker; then two guest submissions (one per
// seeded page, the second through the repeated block) → responses list, detail, review → complete ZIP export.
// @admin pins it to desktop Chromium; the respondent spec (site/forms-live) runs the guest flow on every device.
const run = runMarker('admin');
const newLabel = `Reviewer note ${run}`;
const submissions: {page: keyof typeof formPages; answers: ProposalAnswers}[] = [
  {page: 'a', answers: proposalAnswers(`${run}-a`, 'Research')},
  {page: 'b', answers: proposalAnswers(`${run}-b`, 'Industry')},
];
let formPk = '';

async function openFormsList(page: Page) {
  await adminLogin(page);
  await expectLoggedInAdmin(page);
  const navLink = page.getByRole('link', {name: 'Dynamic Forms', exact: true}).first();
  if (await navLink.isVisible()) await navLink.click();
  else await page.goto(formsListUrl, {waitUntil: 'domcontentloaded'});
  await expect(page).toHaveURL(/\/admin\/dynamic_forms\/dynamicform\//);
  formPk = await formPkFromList(page, formTitle);
}

async function submitAsGuest(browser: Browser, baseURL: string, route: string, instances: number, index: number, answers: ProposalAnswers) {
  const context = await browser.newContext({baseURL});
  const page = await context.newPage();
  await openFormPage(page, route, instances);
  const form = formInstances(page).nth(index);
  await fillProposal(form, answers);
  await submitProposal(form);
  await context.close();
}

test.describe.serial('Dynamic Forms admin flow (live backend)', {tag: '@admin'}, () => {
  test('lists the seeded form with its status, response count and pages', async ({page}) => {
    await openFormsList(page);
    const row = page.locator('tr', {hasText: formTitle}).first();
    await expect(row).toContainText('Open');
    await expect(row.locator('.field-responses_column')).toHaveText(/^\s*\d+\s*$/);
    await expect(row.getByRole('link', {name: formPages.a.title})).toBeVisible();
    await expect(row.getByRole('link', {name: formPages.b.title})).toBeVisible();
  });

  test('adds, edits and reorders a question in the builder, previews it and saves', async ({page}, testInfo) => {
    await openFormsList(page);
    await page.locator('tr', {hasText: formTitle}).first().getByRole('link', {name: formTitle, exact: true}).click();
    const builder = page.locator('#dynamic-form-builder');
    const cards = builder.locator('[data-df-card]');
    // Playwright retries the whole serial group against the same database. A later failure can leave our note saved.
    if (testInfo.retry > 0) {
      await expect(builder.locator('[data-df-card="q_consent"]')).toBeVisible();
      if (await cards.count() === 7) {
        const previous = cards.nth(5);
        await expect(previous.locator('[data-df-title-for]')).toHaveText(/^Reviewer note admin-[a-z0-9]+-[a-z0-9]+$/);
        await previous.locator('[data-df-action="delete"]').click();
        await previous.locator('[data-df-action="delete-confirm"]').click();
      }
    }
    await expect(cards).toHaveCount(6);

    await builder.getByRole('button', {name: 'Add Short answer'}).click();
    await expect(cards).toHaveCount(7);
    const added = cards.nth(6);
    const addedId = await added.getAttribute('data-df-card');
    await added.getByLabel('Question', {exact: true}).fill(newLabel);
    await expect(added.locator('[data-df-title-for]')).toHaveText(newLabel);

    await added.focus();
    await page.keyboard.press('Alt+ArrowUp');
    await expect(cards.nth(5)).toHaveAttribute('data-df-card', addedId!);
    await expect(cards.nth(6)).toContainText('Consent');

    await page.locator('[data-df-tab="preview"]').click();
    const preview = page.frameLocator('iframe.df-preview__iframe');
    await expect(preview.getByText(newLabel)).toBeVisible({timeout: 20_000});

    await page.locator('[data-df-tab="questions"]').click();
    await saveAndReload(page);
    await expect(cards).toHaveCount(7);
    await expect(cards.nth(5).locator('[data-df-title-for]')).toHaveText(newLabel);
  });

  test('publishes the edited draft as a new version from the confirmation page', async ({page}) => {
    await openFormsList(page);
    await page.goto(`${formsListUrl}${formPk}/change/`, {waitUntil: 'domcontentloaded'});
    await page.locator(`a[href$="/${formPk}/publish/"]`).first().click();
    const confirmPage = page.locator('[data-df-confirm]');
    await expect(confirmPage).toContainText('Respondents get the current draft as soon as you publish.');
    await expect(confirmPage.getByRole('row', {name: /Questions in the draft/})).toContainText('7');
    await page.locator('[data-df-confirm-button]').click();
    await confirmTypedIfRequired(page);
    await expect(page).toHaveURL(new RegExp(`/dynamicform/${formPk}/change/`));
    await expect(page.locator('body')).toContainText(/was published \(version (?:[2-9]|[1-9]\d+)\)/);
  });

  test('the CMS page editor lists the form in the Dynamic Form block picker', async ({page}) => {
    await openFormsList(page);
    await page.locator('tr', {hasText: formTitle}).first().getByRole('link', {name: formPages.a.title}).click();
    await expect(page).toHaveURL(/\/admin\/cms\/cmspage\/[^/]+\/change\//);
    const picker = page.locator('.cms-dynamic-form-picker').first();
    await expect(picker).toBeVisible();
    await expect(picker.locator('select option:checked')).toHaveText(`${formTitle} (${formSlug}) — Open`);
    await expect(picker.locator('.cms-dynamic-form-status')).toContainText('Status: Open.');
    await expect(picker.getByRole('link', {name: 'Edit selected form'})).toHaveAttribute('href', new RegExp(`/dynamicform/${formPk}/change/`));
    await expect(picker.getByRole('link', {name: 'View responses'})).toHaveAttribute('href', new RegExp(`form__id__exact=${formPk}`));
  });

  test('guests submit on both seeded pages (the second through the repeated block)', async ({browser}, testInfo) => {
    const baseURL = String(testInfo.project.use.baseURL ?? 'http://127.0.0.1:4173');
    await submitAsGuest(browser, baseURL, formPages.a.route, 1, 0, submissions[0].answers);
    await submitAsGuest(browser, baseURL, formPages.b.route, 2, 1, submissions[1].answers);
  });

  test('lists both responses with their source pages and reviews one on its detail page', async ({page}) => {
    await adminLogin(page);
    await page.goto(`${responsesListUrl}?form__id__exact=${formPk}&q=${encodeURIComponent(run)}`);
    const rows = page.locator('#result_list tbody tr');
    await expect(rows).toHaveCount(2);
    const rowA = rows.filter({hasText: `${formPages.a.title} (${formPages.a.route})`});
    await expect(rowA).toHaveCount(1);
    await expect(rows.filter({hasText: `${formPages.b.title} (${formPages.b.route})`})).toHaveCount(1);

    await rowA.locator('th a, td a').first().click();
    const answers = page.locator('[data-df-answers]');
    await expect(answers).toContainText(submissions[0].answers.title);
    await expect(answers).toContainText(submissions[0].answers.email);
    const fileLink = answers.locator('[data-df-file] a', {hasText: submissions[0].answers.file.name});
    const download = await page.request.get(new URL((await fileLink.getAttribute('href'))!, apiBaseUrl).toString());
    expect(download.status()).toBe(200);
    expect(Buffer.from(await download.body()).equals(submissions[0].answers.file.buffer)).toBe(true);

    await page.locator('input[name="reviewed"]').check();
    await saveAndReload(page);
    await expect(page.locator('input[name="reviewed"]')).toBeChecked();
  });

  test('exports both responses as a complete ZIP and downloads it', async ({page}) => {
    await adminLogin(page);
    await page.goto(`${responsesListUrl}?form__id__exact=${formPk}&q=${encodeURIComponent(run)}`);
    await expect(page.locator('#result_list tbody tr')).toHaveCount(2);
    await page.locator('#result_list tbody input[name="_selected_action"]').evaluateAll((boxes) => boxes.forEach((box) => (box as HTMLInputElement).click()));
    await page.locator('select[name="action"]').selectOption('export_responses');
    await page.getByTitle('Run the selected action').click();
    await confirmTypedIfRequired(page);

    await expect(page.locator('[data-df-export-selected]')).toContainText('2 submitted responses selected.');
    await page.getByRole('radio', {name: 'Complete archive (ZIP)'}).check();
    await page.getByRole('button', {name: 'Request export'}).click();
    const downloadLink = page.locator('a[data-export-download]:not([hidden])').first();
    await expect(page.locator('[data-export-actions] a[href*="/download/"]')).toBeVisible({timeout: 90_000});
    await expect(downloadLink).toBeVisible();
    await expect(page.getByText(/\.zip$/i).first()).toBeVisible();

    const response = await page.request.get(new URL((await downloadLink.getAttribute('href'))!, apiBaseUrl).toString());
    expect(response.status()).toBe(200);
    const entries = readZip(Buffer.from(await response.body()));
    const names = entries.map((entry) => entry.name);
    expect(names).toEqual(expect.arrayContaining(['Responses.xlsx', 'Responses.csv']));
    for (const {answers} of submissions) {
      const attachment = entries.find((entry) => /^Attachments\/\d{4}_[^/]+\/[^/]+$/.test(entry.name) && entry.name.endsWith(`/${answers.file.name}`));
      expect(attachment, `${answers.file.name} is in the archive`).toBeDefined();
      expect(attachment!.data.equals(answers.file.buffer)).toBe(true);
    }
    expect(names.filter((name) => name.startsWith('Attachments/'))).toHaveLength(2);

    const records = csvRecords(entries.find((entry) => entry.name === 'Responses.csv')!.data.toString('utf8'));
    expect(records).toHaveLength(2);
    expect(records.map((record) => record['Source route']).sort()).toEqual([formPages.a.route, formPages.b.route]);
    expect(records.map((record) => record['Project title']).sort()).toEqual(submissions.map((item) => item.answers.title).sort());
  });
});
