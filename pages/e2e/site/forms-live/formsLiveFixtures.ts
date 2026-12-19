import {expect, type Locator, type Page} from '@playwright/test';

// The live Dynamic Forms seed (manage.py seed_admin_e2e): the public form "E2E Project Proposal" placed once on
// /e2e-forms-a and twice on /e2e-forms-b. Shared by the respondent spec and the live admin spec.
export const formSlug = 'e2e-project-proposal';
export const formTitle = 'E2E Project Proposal';
export const confirmationMessage = 'Thanks! Your E2E project proposal was received.';
export const formPages = {
  a: {route: '/e2e-forms-a', title: 'E2E Forms A'},
  b: {route: '/e2e-forms-b', title: 'E2E Forms B'},
} as const;

// Notices after which a respondent simply submits again: a new version was published meanwhile (answers kept), or a
// transient server error. The local E2E backend runs on SQLite, where two submissions to the same form at the same
// instant can fail with "database is locked" (PostgreSQL, used in CI and production, serializes them on the row lock).
const RETRY_NOTICE = /This form was updated|We couldn't submit your response/i;

export interface ProposalAnswers {
  title: string;
  summary: string;
  email: string;
  track: 'Research' | 'Industry';
  file: {name: string; mimeType: string; buffer: Buffer};
}

/** A marker unique to one test run, so a spec finds its own responses among other runs' and projects'. */
export function runMarker(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

/** A small, well-formed one-page PDF (it passes the server's %PDF- signature check). */
export function makePdf(name: string, text: string): ProposalAnswers['file'] {
  const body = [
    '%PDF-1.4',
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
    '3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] >> endobj',
    `% ${text.replace(/[^\x20-\x7e]/g, '')}`,
    'trailer << /Root 1 0 R >>',
    '%%EOF',
    '',
  ].join('\n');
  return {name, mimeType: 'application/pdf', buffer: Buffer.from(body, 'latin1')};
}

export function proposalAnswers(marker: string, track: ProposalAnswers['track'] = 'Research'): ProposalAnswers {
  return {
    title: `E2E proposal ${marker}`,
    summary: `Summary written by the browser test ${marker}.`,
    email: `e2e-respondent+${marker.toLowerCase().replace(/[^a-z0-9]/g, '')}@example.com`,
    track,
    file: makePdf(`${marker}-proposal.pdf`, marker),
  };
}

/** Every rendered instance of the seeded form on the current page, in page order. */
export function formInstances(page: Page): Locator {
  return page.locator('section.dynamic-form').filter({has: page.getByRole('heading', {name: formTitle, exact: true})});
}

/** Opens a seeded CMS page and waits until the given instance of the form is ready to fill. */
export async function openFormPage(page: Page, route: string, expectedInstances: number): Promise<void> {
  const response = await page.goto(route, {waitUntil: 'domcontentloaded'});
  expect(response?.status(), `${route} should load`).toBeLessThan(400);
  await expect(formInstances(page)).toHaveCount(expectedInstances, {timeout: 20_000});
}

/** Fills one form instance like a respondent: text, email, a radio, a PDF upload (waits for it) and consent. */
export async function fillProposal(form: Locator, answers: ProposalAnswers, extra?: ProposalAnswers['file']): Promise<void> {
  await expect(form.getByRole('button', {name: 'Submit', exact: true})).toBeVisible();
  await form.getByLabel(/^Project title/).fill(answers.title);
  await form.getByLabel(/^Summary/).fill(answers.summary);
  await form.getByLabel(/^Contact email/).fill(answers.email);
  await form.getByRole('radio', {name: answers.track}).check();
  await form.locator('input[type="file"]').setInputFiles(extra ? [answers.file, extra] : answers.file);
  const files = form.getByRole('list', {name: /^Files for Proposal/});
  await expect(files).toContainText(answers.file.name);
  if (extra) await expect(files).toContainText(extra.name);
  await expect(files.locator('.dynamic-form-file--done')).toHaveCount(extra ? 2 : 1, {timeout: 30_000});
  await expect(files).toContainText('Uploaded.');
  await form.getByRole('checkbox', {name: 'I agree'}).check();
}

/**
 * Submits one instance and waits for its confirmation. A concurrent spec (the live admin flow) may publish a new
 * version meanwhile: the form then reloads the definition, keeps the answers and asks to submit again, which is
 * exactly what a respondent does (the retry reuses the submission key, so it can never create a second response).
 */
export async function submitProposal(form: Locator): Promise<void> {
  const submit = form.getByRole('button', {name: 'Submit', exact: true});
  const confirmation = form.getByRole('status').filter({hasText: confirmationMessage});
  for (let attempt = 0; attempt < 3; attempt += 1) {
    await submit.click();
    const outcome = await Promise.race([
      confirmation.waitFor({timeout: 30_000}).then(() => 'confirmed' as const, () => null),
      form.getByText(RETRY_NOTICE).first().waitFor({timeout: 30_000}).then(() => 'retry' as const, () => null),
    ]);
    if (outcome !== 'retry') break;
    await expect(submit).toBeEnabled();
    // Republishing clears consent. The respondent must affirm the current statement before retrying.
    await form.getByRole('checkbox', {name: 'I agree'}).check();
  }
  await expect(confirmation).toBeVisible();
  await expect(form.getByRole('button', {name: 'Submit another response'})).toBeVisible();
}
