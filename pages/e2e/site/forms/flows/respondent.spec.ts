// A visitor fills a multi-page dynamic form placed on a CMS page: validation with the error summary, page
// navigation and progress, submit, confirmation, exactly one POST per submission, mobile layout and axe.
import AxeBuilder from '@axe-core/playwright';
import type {Page} from '@playwright/test';
import {test, expect} from '../../../helpers/fixtures';
import {mockCmsPage} from '../../../helpers';
import {formBlock, formDefinition, formPage, instanceSelector, multiPageDefinition} from '../support/definitions';
import {horizontalOverflow, mockDynamicForm, type FormMockOptions} from '../support/formMocks';

async function openWorkshop(page: Page, options: FormMockOptions = {}) {
  await mockCmsPage(page, 'workshop-page', formPage('workshop-page', [formBlock('workshop', 0)]));
  const mock = await mockDynamicForm(page, multiPageDefinition(), options);
  await page.goto('/workshop-page', {waitUntil: 'domcontentloaded'});
  const form = page.locator(instanceSelector('workshop', 0));
  await expect(form.getByRole('heading', {name: 'Workshop sign-up'})).toBeVisible();
  return {mock, form};
}

test('a multi-page form validates, moves between pages and submits once', {tag: '@core'}, async ({page}) => {
  const {mock, form} = await openWorkshop(page);
  await expect(form.getByText('Reserve a seat at the spring workshop.')).toBeVisible();
  await expect(form.getByText('Page 1 of 3', {exact: true})).toBeVisible();
  await expect(form.locator('progress.dynamic-form-progress-bar')).toHaveAttribute('value', '1');

  await form.getByRole('button', {name: 'Next', exact: true}).click();
  const summary = form.locator('.dynamic-form-summary');
  await expect(summary).toBeFocused();
  await expect(summary).toContainText('Please fix 2 problems:');
  await expect(form.getByText('Page 1 of 3', {exact: true})).toBeVisible();
  await summary.getByRole('link', {name: 'Email address: This question is required.'}).click();
  await expect(form.getByRole('textbox', {name: 'Email address'})).toBeFocused();

  await form.getByRole('textbox', {name: 'Full name'}).fill('Ada Lovelace');
  await form.getByRole('textbox', {name: 'Email address'}).fill('not-an-email');
  await form.getByRole('button', {name: 'Next', exact: true}).click();
  await expect(summary).toContainText('Please fix 1 problem:');
  await expect(form.getByText('Enter a valid email address.').first()).toBeVisible();
  await form.getByRole('textbox', {name: 'Email address'}).fill('ada@example.com');
  await form.getByRole('button', {name: 'Next', exact: true}).click();

  await expect(form.getByText('Page 2 of 3', {exact: true})).toBeVisible();
  await expect(summary).toHaveCount(0);
  await form.getByRole('button', {name: 'Back', exact: true}).click();
  await expect(form.getByRole('textbox', {name: 'Full name'})).toHaveValue('Ada Lovelace');
  await form.getByRole('button', {name: 'Next', exact: true}).click();
  await form.getByRole('radio', {name: 'Data'}).check();
  await form.getByRole('button', {name: 'Next', exact: true}).click();

  await expect(form.getByText('Page 3 of 3', {exact: true})).toBeVisible();
  await expect(form.locator('progress.dynamic-form-progress-bar')).toHaveAttribute('value', '3');
  await form.getByRole('textbox', {name: 'Comments'}).fill('Looking forward to it.');
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.getByText('You must agree to continue.').first()).toBeVisible();
  expect(mock.submissions).toHaveLength(0);
  await form.getByRole('checkbox').check();
  await form.getByRole('button', {name: 'Submit', exact: true}).click();

  const confirmation = form.locator('.dynamic-form-confirmation');
  await expect(confirmation).toContainText('Thanks! Your seat is reserved.');
  await expect(confirmation).toBeFocused();
  expect(mock.submissions).toHaveLength(1);
  expect(mock.submissions[0]).toMatchObject({
    version_id: 'version-workshop-1',
    source: {kind: 'page', route: '/workshop-page', sort_order: 0},
    answers: {name: 'Ada Lovelace', email: 'ada@example.com', track: 'o2', comments: 'Looking forward to it.', agree: true},
  });
  expect(mock.submissions[0].submission_key).toMatch(/^[0-9a-f-]{36}$/);
});

test('a double click on Submit sends exactly one POST', {tag: '@core'}, async ({page}) => {
  await mockCmsPage(page, 'quick', formPage('quick', [formBlock('feedback', 0)]));
  const mock = await mockDynamicForm(page, formDefinition(), {submitDelayMs: 700});
  let posts = 0;
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/dynamic-forms/feedback/responses/')) posts += 1;
  });
  await page.goto('/quick', {waitUntil: 'domcontentloaded'});
  const form = page.locator(instanceSelector('feedback', 0));
  await form.getByRole('textbox', {name: 'Your name'}).fill('Grace');
  await form.getByRole('button', {name: 'Submit', exact: true}).dblclick();
  await expect(form.getByRole('button', {name: 'Submitting…'})).toBeDisabled();
  await expect(form.locator('.dynamic-form-confirmation')).toContainText('Thanks! Your seat is reserved.');
  // Two synchronous clicks on a fresh response: the in-flight guard still sends one request.
  await form.getByRole('button', {name: 'Submit another response'}).click();
  await form.getByRole('textbox', {name: 'Your name'}).fill('Grace again');
  await form.getByRole('button', {name: 'Submit', exact: true}).evaluate((button: HTMLButtonElement) => {
    button.click();
    button.click();
  });
  await expect(form.locator('.dynamic-form-confirmation')).toBeVisible();
  await page.waitForTimeout(300);
  expect(posts).toBe(2);
  expect(mock.submissions.map((payload) => payload.answers.name)).toEqual(['Grace', 'Grace again']);
  expect(mock.submissions[0].submission_key).not.toBe(mock.submissions[1].submission_key);
});

test('the form fits the viewport without horizontal scrolling', {tag: '@core'}, async ({page}) => {
  const {form} = await openWorkshop(page);
  await form.getByRole('button', {name: 'Next', exact: true}).click();
  await expect(form.locator('.dynamic-form-summary')).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
  const viewport = page.viewportSize();
  const box = await form.boundingBox();
  expect(box).not.toBeNull();
  if (viewport && box) expect(box.x + box.width).toBeLessThanOrEqual(viewport.width + 1);
  const next = await form.getByRole('button', {name: 'Next', exact: true}).boundingBox();
  if (viewport && next) expect(next.x + next.width).toBeLessThanOrEqual(viewport.width);
});

test('the rendered form has no serious or critical axe violations', async ({page}) => {
  const {form} = await openWorkshop(page);
  const serious = async () => {
    const results = await new AxeBuilder({page})
      .include(instanceSelector('workshop', 0))
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();
    return results.violations
      .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
      .map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`);
  };
  expect(await serious()).toEqual([]);
  await form.getByRole('button', {name: 'Next', exact: true}).click();
  await expect(form.locator('.dynamic-form-summary')).toBeVisible();
  expect(await serious()).toEqual([]);
});
