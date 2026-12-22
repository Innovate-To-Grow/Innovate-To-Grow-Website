// dynamic_forms/js/exports/status.js: the live status of response exports on CMS → Dynamic Forms → Exports. Each
// queued or running widget polls its status URL, shows progress, reveals the download link when the export
// completes, backs off on 429 and never follows a URL that is not a same-origin path.
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, installPollBackoff, jsonResponse, readRepoFile} from '@/__tests__/core/adminStatic';

const SCRIPT = readRepoFile('src/apps/dynamic_forms/static/dynamic_forms/js/exports/status.js');
const STATUS_URL = '/admin/dynamic_forms/dynamicformexport/1/status/';
const DOWNLOAD_URL = '/admin/dynamic_forms/dynamicformexport/1/download/';
const fetchMock = vi.fn();

// The markup DynamicFormExportAdmin's status widget renders (admin/exports/displays.py::status_widget).
const widget = (status: string, url = STATUS_URL) => `
  <div class="dynamic-form-export" data-export-status-url="${url}" data-status="${status}">
    <span data-export-status-text aria-live="polite">${status}</span>
    <progress max="100" value="0" aria-label="Export progress" data-export-progress></progress>
    <a data-export-download href="" hidden>Download</a>
  </div>`;

const mount = (html: string) => {
  document.body.innerHTML = html;
  window.eval(SCRIPT);
};

const text = () => document.querySelector('[data-export-status-text]')?.textContent;
const link = () => document.querySelector<HTMLAnchorElement>('[data-export-download]') as HTMLAnchorElement;
const bar = () => document.querySelector<HTMLProgressElement>('[data-export-progress]') as HTMLProgressElement;
const tick = async (ms = 2000) => {
  await vi.advanceTimersByTimeAsync(ms);
  await flush();
};

const payload = (fields: Record<string, unknown>) => ({
  status: 'running', status_label: 'Running', processed: 0, total: 4, percent: 0, error: '', download_url: null,
  ...fields,
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
  installPollBackoff();
});

afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  delete (window as unknown as {I2GPollBackoff?: unknown}).I2GPollBackoff;
});

describe('export status widget', () => {
  it.each(['completed', 'failed'])('refreshes detail fields and actions once when %s', async (status) => {
    const reload = vi.fn();
    vi.stubGlobal('location', {reload});
    fetchMock
      .mockResolvedValueOnce(jsonResponse(200, payload({total: 1})))
      .mockResolvedValue(jsonResponse(200, payload({status})));
    mount(widget('queued') + '<div data-export-actions></div>');

    await tick();
    expect(text()).toBe('Running — 0 of 1 response');
    expect(reload).not.toHaveBeenCalled();
    await tick(10000);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('updates the completed row’s count and expiry without reloading the exports list', async () => {
    const reload = vi.fn();
    vi.stubGlobal('location', {reload});
    fetchMock.mockResolvedValue(jsonResponse(200, payload({
      status: 'completed', status_label: 'Completed', processed: 1, expires_display: 'Jan. 7, 2027, noon',
    })));
    mount(`<table><tr><td>${widget('completed')}</td><td class="field-expires_at">Existing</td></tr>
      <tr><td>${widget('running')}</td><td class="field-expires_at">-</td></tr></table>`);

    await tick();
    expect(document.querySelector('tr:last-child [data-export-status-text]')?.textContent).toBe('Completed — 1 response');
    expect(document.querySelector('tr:first-child .field-expires_at')?.textContent).toBe('Existing');
    expect(document.querySelector('tr:last-child .field-expires_at')?.textContent).toBe('Jan. 7, 2027, noon');
    expect(reload).not.toHaveBeenCalled();
  });

  it('shows progress, then the download link, and stops polling once the export completes', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(200, payload({processed: 2, percent: 50})))
      .mockResolvedValue(
        jsonResponse(200, payload({status: 'completed', status_label: 'Completed', processed: 4, percent: 100,
          download_url: DOWNLOAD_URL})),
      );
    mount(widget('running'));

    await tick();
    expect(fetchMock).toHaveBeenCalledWith(STATUS_URL, expect.objectContaining({credentials: 'same-origin'}));
    expect(text()).toBe('Running — 2 of 4 responses');
    expect(bar().value).toBe(50);
    expect(link().hidden).toBe(true);

    await tick();
    expect(text()).toBe('Completed — 4 responses');
    expect(bar().hidden).toBe(true);
    expect(link().hidden).toBe(false);
    expect(link().getAttribute('href')).toBe(DOWNLOAD_URL);

    await tick(10000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('shows a failure and the note of an automatic retry', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(200, payload({status: 'queued', status_label: 'Queued', error: 'Retrying.'})))
      .mockResolvedValue(jsonResponse(200, payload({status: 'failed', status_label: 'Failed', error: 'Nope.'})));
    mount(widget('queued'));

    await tick();
    expect(text()).toBe('Queued: Retrying.');
    await tick();
    expect(text()).toBe('Failed: Nope.');
    expect(link().hidden).toBe(true);
    await tick(10000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('never links or fetches anything but a same-origin path', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, payload({status: 'completed', status_label: 'Completed', download_url: '//evil.example/x'})),
    );
    mount(widget('running') + widget('running', '//evil.example/status/'));

    await tick();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(STATUS_URL, expect.anything());
    expect(link().hidden).toBe(true);
    expect(link().getAttribute('href')).toBe('');
  });

  it('leaves finished exports alone and waits for a slow answer instead of stacking requests', async () => {
    mount(widget('completed'));
    await tick(10000);
    expect(fetchMock).not.toHaveBeenCalled();

    let answer: (value: Response) => void = () => undefined;
    fetchMock.mockReturnValueOnce(new Promise<Response>((resolve) => { answer = resolve; }));
    fetchMock.mockResolvedValue(jsonResponse(200, payload({processed: 3, percent: 75})));
    mount(widget('running'));
    await tick(8000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    answer(jsonResponse(200, payload({processed: 1, percent: 25})));
    await flush();
    expect(text()).toBe('Running — 1 of 4 responses');
    await tick();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('backs off on 429 and gives up after repeated errors', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(429, {detail: 'Too many requests.'}, {'Retry-After': '6'}))
      .mockResolvedValue(new Response('boom', {status: 500}));
    mount(widget('running'));

    await tick();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await tick(4000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await tick(2000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (let round = 0; round < 6; round += 1) await tick();
    expect(fetchMock).toHaveBeenCalledTimes(6);
    await tick(20000);
    expect(fetchMock).toHaveBeenCalledTimes(6);
    expect(text()).toBe('running');
  });
});
