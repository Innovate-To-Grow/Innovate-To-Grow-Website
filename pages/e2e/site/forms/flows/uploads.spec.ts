// File questions: an upload in progress blocks submitting, finished uploads can be removed (the temporary upload
// is deleted), oversized and disallowed files are refused before anything is sent, and the answer carries ids.
import {test, expect} from '../../../helpers/fixtures';
import {mockCmsPage} from '../../../helpers';
import {formBlock, formDefinition, formPage, instanceSelector, question} from '../support/definitions';
import {mockDynamicForm} from '../support/formMocks';

const documentsForm = formDefinition({
  slug: 'documents',
  title: 'Send documents',
  items: [
    question('docs', 'file_upload', {
      label: 'Supporting documents',
      required: true,
      config: {allowed_types: ['pdf', 'png'], max_files: 2, max_file_size_mb: 1},
    }),
  ],
});

const file = (name: string, mimeType: string, size: number) => ({name, mimeType, buffer: Buffer.alloc(size, 0x41)});

test('uploads show progress, can be removed, and refuse oversized or disallowed files', {tag: '@core'}, async ({page}) => {
  let release: () => void = () => {};
  const uploadGate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await mockCmsPage(page, 'documents-page', formPage('documents-page', [formBlock('documents', 0)]));
  const mock = await mockDynamicForm(page, documentsForm, {uploadGate});
  await page.goto('/documents-page', {waitUntil: 'domcontentloaded'});
  const form = page.locator(instanceSelector('documents', 0));
  await expect(form.getByText('Allowed types: PDF, PNG. Up to 2 files, 1 MB each.', {exact: false})).toBeVisible();
  const picker = form.locator('input[type="file"]');

  await picker.setInputFiles(file('brief.pdf', 'application/pdf', 2048));
  await expect(form.getByRole('progressbar', {name: 'Uploading brief.pdf'})).toBeVisible();
  await expect(form.getByText(/Uploading… \d+%/)).toBeVisible();
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.getByText('Wait for your files to finish uploading.').first()).toBeVisible();
  expect(mock.submissions).toHaveLength(0);

  release();
  await expect(form.getByText('Uploaded.')).toBeVisible();
  await expect(form.getByRole('progressbar')).toHaveCount(0);
  expect(mock.uploads).toEqual([{field_id: 'docs', name: 'brief.pdf'}]);

  await picker.setInputFiles([file('huge.pdf', 'application/pdf', 1_500_000), file('setup.exe', 'application/octet-stream', 100)]);
  await expect(form.getByText('huge.pdf is larger than 1 MB.')).toBeVisible();
  await expect(form.getByText('setup.exe: this type of file is not accepted.')).toBeVisible();
  expect(mock.uploads).toHaveLength(1);

  await form.getByRole('button', {name: 'Remove brief.pdf'}).click();
  await expect(form.getByText('brief.pdf')).toHaveCount(0);
  await expect.poll(() => mock.deletedUploads).toEqual(['00000000-0000-4000-8000-000000000001']);

  await picker.setInputFiles(file('final.png', 'image/png', 4096));
  await expect(form.getByText('Uploaded.')).toBeVisible();
  await form.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(form.locator('.dynamic-form-confirmation')).toBeVisible();
  expect(mock.submissions[0].answers).toEqual({docs: ['00000000-0000-4000-8000-000000000002']});
});
