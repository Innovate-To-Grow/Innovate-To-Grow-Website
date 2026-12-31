import {inflateRawSync} from 'node:zlib';
import {expect, type Page} from '@playwright/test';

import {apiBaseUrl} from './adminFixtures';

// Helpers of the live Dynamic Forms admin spec: admin URLs, the typed save confirmation, and a reader for the export
// archive (ZIP central directory + stored/deflated entries via node:zlib, so no new dependency) and its CSV.
export const formsListUrl = `${apiBaseUrl}/admin/dynamic_forms/dynamicform/`;
export const responsesListUrl = `${apiBaseUrl}/admin/dynamic_forms/dynamicformresponse/`;

/** Submit the unsaved preview, then restore the fixture's confirmation before saving the builder. */
export async function checkDraftPreview(page: Page, newLabel: string, previewMessage: string): Promise<void> {
  await page.locator('[data-df-tab="settings"]').click();
  const confirmation = page.locator('#id_confirmation_message');
  const savedMessage = await confirmation.inputValue();
  await confirmation.fill(previewMessage);
  await page.locator('[data-df-tab="preview"]').click();
  const preview = page.frameLocator('iframe.df-preview__iframe');
  await expect(preview.getByText(newLabel)).toBeVisible({timeout: 20_000});
  await preview.getByLabel(/^Project title/).fill('Preview only');
  await preview.getByRole('checkbox', {name: 'I agree'}).check();
  await preview.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(preview.getByText('Preview — nothing was submitted.')).toBeVisible();
  await expect(preview.getByText(previewMessage, {exact: true})).toBeVisible();

  await page.locator('[data-df-tab="settings"]').click();
  await confirmation.fill(savedMessage);
}

/** Completes the core admin's typed confirmation (ADMIN_REQUIRE_CONFIRMATION) when a save or action asks for it. */
export async function confirmTypedIfRequired(page: Page): Promise<void> {
  if (!/\/confirm-(change|action)\//.test(page.url())) return;
  const word = JSON.parse((await page.locator('#confirmation-word-data').textContent()) ?? '""') as string;
  await page.locator('#confirm-input').fill(word);
  await Promise.all([
    page.waitForEvent('domcontentloaded'),
    page.locator('#confirm-btn, button[type="submit"]').first().click(),
  ]);
}

/** A POST redirect can arrive while Chromium is still replacing the page. Wait for the new document before reloading. */
export async function saveAndReload(page: Page): Promise<void> {
  await Promise.all([
    page.waitForResponse((response) => response.request().isNavigationRequest() && response.request().method() === 'POST' && response.status() === 302),
    page.waitForEvent('domcontentloaded'),
    page.locator('button[name="_continue"], input[name="_continue"]').first().click(),
  ]);
  await confirmTypedIfRequired(page);
  await page.reload({waitUntil: 'domcontentloaded'});
}

/** The form's primary key, read from its Builder link in the forms list. */
export async function formPkFromList(page: Page, title: string): Promise<string> {
  const row = page.locator('tr', {hasText: title}).first();
  const href = await row.getByRole('link', {name: title, exact: true}).getAttribute('href');
  const match = /\/dynamicform\/([0-9a-f-]{36})\/change\//.exec(href ?? '');
  expect(match, `a builder link for ${title}`).not.toBeNull();
  return match![1];
}

export interface ZipEntry {
  name: string;
  data: Buffer;
}

/** Every file entry of a ZIP archive, read from its central directory (stored and deflated entries). */
export function readZip(archive: Buffer): ZipEntry[] {
  const eocd = archive.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  expect(eocd, 'the archive has an end-of-central-directory record').toBeGreaterThanOrEqual(0);
  const count = archive.readUInt16LE(eocd + 10);
  let offset = archive.readUInt32LE(eocd + 16);
  const entries: ZipEntry[] = [];
  for (let index = 0; index < count; index += 1) {
    expect(archive.readUInt32LE(offset), 'a central directory header').toBe(0x02014b50);
    const method = archive.readUInt16LE(offset + 10);
    const compressedSize = archive.readUInt32LE(offset + 20);
    const nameLength = archive.readUInt16LE(offset + 28);
    const extraLength = archive.readUInt16LE(offset + 30);
    const commentLength = archive.readUInt16LE(offset + 32);
    const localOffset = archive.readUInt32LE(offset + 42);
    const name = archive.subarray(offset + 46, offset + 46 + nameLength).toString('utf8');
    const localNameLength = archive.readUInt16LE(localOffset + 26);
    const localExtraLength = archive.readUInt16LE(localOffset + 28);
    const start = localOffset + 30 + localNameLength + localExtraLength;
    const raw = archive.subarray(start, start + compressedSize);
    expect([0, 8], `${name} is stored or deflated`).toContain(method);
    if (!name.endsWith('/')) entries.push({name, data: method === 8 ? inflateRawSync(raw) : Buffer.from(raw)});
    offset += 46 + nameLength + extraLength + commentLength;
  }
  return entries;
}

/** RFC 4180 rows (quoted fields, doubled quotes, CRLF), without the UTF-8 BOM. */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let quoted = false;
  const source = text.replace(/^\uFEFF/, '');
  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    if (quoted) {
      if (char === '"' && source[index + 1] === '"') {
        field += '"';
        index += 1;
      } else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"') quoted = true;
    else if (char === ',') {
      row.push(field);
      field = '';
    } else if (char === '\n' || char === '\r') {
      if (char === '\r' && source[index + 1] === '\n') index += 1;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else field += char;
  }
  if (field || row.length) rows.push([...row, field]);
  return rows;
}

/** CSV rows as objects keyed by the header row. */
export function csvRecords(text: string): Record<string, string>[] {
  const [header, ...rows] = parseCsv(text);
  return rows.map((row) => Object.fromEntries(header.map((name, index) => [name, row[index] ?? ''])));
}
