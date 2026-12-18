// Admin previews are side-effect free: the per-block preview frame (/_block-preview, fed a draft definition by
// postMessage) and the shared CMS page preview (?cms_preview_token=...) both let the reviewer fill, verify, upload
// and "submit", and neither sends a single non-GET request to the API.
import type {Locator, Page} from '@playwright/test';
import {test, expect} from '../../../helpers/fixtures';
import {json} from '../../../mocks/json';
import {formBlock, formDefinition, formPage, question, verifiedQuestion} from '../support/definitions';
import {mockDynamicForm, recordApiWrites} from '../support/formMocks';

const NONCE = 'forms-e2e-nonce';

const draft = (slug: string) =>
  formDefinition({
    slug,
    title: 'Draft application',
    items: [
      question('name', 'short_text', {label: 'Your name', required: true}),
      verifiedQuestion('email', 'email', {label: 'Email address', required: true}),
      question('resume', 'file_upload', {label: 'Resume', config: {allowed_types: ['pdf'], max_files: 1, max_file_size_mb: 5}}),
    ],
  });

/** Fill, verify the email (simulated), pick a file and submit, inside one form instance. */
async function exercise(form: Locator) {
  await expect(form.getByText('Preview — responses are not recorded.')).toBeVisible();
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.locator('.dynamic-form-summary')).toContainText('Please fix 2 problems:');

  await form.getByRole('textbox', {name: 'Your name'}).fill('Reviewer');
  await form.getByRole('textbox', {name: 'Email address'}).fill('reviewer@example.com');
  await form.getByRole('button', {name: 'Send code', exact: true}).click();
  await expect(form.getByText('Preview: a code would be sent to reviewer@example.com.', {exact: false})).toBeVisible();
  await form.getByLabel('Verification code').first().fill('000000');
  await form.getByRole('button', {name: 'Verify', exact: true}).click();
  await expect(form.getByText('This email address is verified.')).toBeVisible();

  await form.locator('input[type="file"]').setInputFiles({
    name: 'resume.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 preview'),
  });
  await expect(form.getByText('resume.pdf')).toBeVisible();
  await expect(form.getByText('Preview: files are listed here but not uploaded.')).toBeVisible();

  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.getByText('Preview — nothing was submitted.')).toBeVisible();
}

async function openBlockPreview(page: Page) {
  await page.route('**/__forms-preview-host', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html><html><head><title>Preview host</title></head><body>
        <iframe id="preview" title="Block preview" src="/_block-preview?nonce=${NONCE}" style="width:960px;height:1600px;border:0"></iframe>
      </body></html>`,
    }),
  );
  await page.goto('/__forms-preview-host', {waitUntil: 'domcontentloaded'});
  const frame = page.frameLocator('#preview');
  await expect(frame.getByText('Waiting for block data...')).toBeVisible();
  const block = {...formBlock('draft-form', 0), data: {...formBlock('draft-form', 0).data, preview_definition: draft('draft-form')}};
  await page.evaluate(
    ({message}) => {
      const target = document.querySelector<HTMLIFrameElement>('#preview')?.contentWindow;
      target?.postMessage(message, window.location.origin);
    },
    {message: {type: 'cms-block-preview', nonce: NONCE, block}},
  );
  return frame.locator('.dynamic-form');
}

test('the block preview frame renders the draft definition and sends nothing', async ({page}) => {
  const writes = recordApiWrites(page);
  const definitionReads: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/dynamic-forms/')) definitionReads.push(request.url());
  });
  const form = await openBlockPreview(page);
  await expect(form.getByRole('heading', {name: 'Draft application'})).toBeVisible();
  await exercise(form);
  // The draft came with the message: the published definition was never fetched.
  expect(definitionReads).toEqual([]);
  expect(writes).toEqual([]);
});

for (const variant of [
  {name: 'shared (token)', api: '**/cms/preview/preview-token-e2e/', query: 'cms_preview_token=preview-token-e2e'},
  {name: 'live', api: '**/cms/live-preview/page-e2e/', query: 'cms_live_preview=page-e2e'},
]) {
  test(`a ${variant.name} CMS page preview renders the form in preview mode and sends nothing`, async ({page}) => {
    const writes = recordApiWrites(page);
    const mock = await mockDynamicForm(page, draft('shared-form'));
    await page.route(variant.api, (route) => route.fulfill(json(formPage('apply-preview', [formBlock('shared-form', 1)]))));
    await page.goto(`/apply-preview?${variant.query}`, {waitUntil: 'domcontentloaded'});
    const notice = page.getByRole('button', {name: 'OK', exact: true});
    // The live preview opens with a notice over the page; the reviewer dismisses it.
    if (variant.name === 'live') await notice.click();
    const form = page.locator('#dynamic-form-shared-form-1');
    await expect(form.getByRole('heading', {name: 'Draft application'})).toBeVisible();
    await exercise(form);
    expect(mock.submissions).toEqual([]);
    expect(mock.codeSends).toEqual([]);
    expect(mock.uploads).toEqual([]);
    expect(writes).toEqual([]);
  });
}
