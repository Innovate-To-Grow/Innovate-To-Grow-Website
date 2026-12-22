// Regression: the campaign / SMS send-status pages' Live Activity and counters, driven by the real
// template scripts with status.json payloads shaped like the server's (campaign/views/status.py, sms_campaign/views.py).
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {flush, inlineScripts, installPollBackoff, jsonResponse, templateMarkup} from '@/__tests__/core/adminStatic';

const fetchMock = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-11-02T12:00:00Z'));
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
  installPollBackoff();
});

afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

function open(template: string, total: string) {
  const vars = {status_json_url: '/admin/status/', 'campaign.total_recipients': total};
  document.body.innerHTML = templateMarkup(template, 'content', vars);
  for (const script of inlineScripts(template, vars)) window.eval(script);
}

const activity = () =>
  [...document.querySelectorAll('#activity-log > div')].map((el) => (el.textContent || '').replace(/\s+/g, ' ').trim());

describe('email campaign send status: Live Activity', () => {
  it('does not label in-flight, deferred or delivered recipients as FAIL', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, {
        status: 'sending',
        total: 4,
        sent: 1,
        failed: 0,
        queued: 2,
        paused: 0,
        recent_logs: [
          {email: 'proc@example.com', name: 'Pat Proc', status: 'processing', error: '', sent_at: null},
          {
            email: 'wait@example.com',
            name: '',
            status: 'retry',
            error: 'Waiting for the delivery rate; scheduled to send later.',
            sent_at: null,
          },
          {email: 'deliv@example.com', name: '', status: 'delivered', error: '', sent_at: '2026-11-02T11:59:00Z'},
          {email: 'sent@example.com', name: '', status: 'sent', error: '', sent_at: '2026-11-02T11:58:00Z'},
        ],
        failed_logs: [],
      }),
    );
    open('src/apps/mail/templates/admin/mail/emailcampaign_send/send_status.html', '4');
    await flush();
    const lines = activity();
    expect(lines.find((line) => line.includes('proc@example.com'))).not.toContain('FAIL');
    expect(lines.find((line) => line.includes('wait@example.com'))).not.toContain('FAIL');
    expect(lines.find((line) => line.includes('deliv@example.com'))).not.toContain('FAIL');
    expect(lines.find((line) => line.includes('wait@example.com'))).toContain('WAITING');
    expect(document.getElementById('count-failed')?.textContent).toBe('0');
  });
});

describe('SMS campaign send status: counters', () => {
  it('does not count an opted-out recipient as Pending, so a finished campaign reaches 100%', async () => {
    // aggregate_campaign: total counts every log (opted_out included); sent/failed leave opted_out out.
    fetchMock.mockResolvedValue(
      jsonResponse(200, {
        status: 'sent',
        total: 3,
        sent: 2,
        failed: 0,
        opted_out: 1,
        error_message: '',
        started_at: '2026-11-02T11:58:00Z',
        recent_logs: [
          {phone: '+12095550101', name: '', status: 'opted_out', error: 'Opted out', sent_at: null},
          {phone: '+12095550102', name: '', status: 'sent', error: '', sent_at: '2026-11-02T11:58:00Z'},
          {phone: '+12095550103', name: '', status: 'sent', error: '', sent_at: '2026-11-02T11:58:01Z'},
        ],
        failed_logs: [],
      }),
    );
    open('src/apps/mail/templates/admin/mail/sms/campaign/send_status.html', '3');
    await flush();
    const status = document.getElementById('status-text')?.textContent;
    const pending = document.getElementById('count-pending')?.textContent;
    const label = document.getElementById('progress-label')?.textContent;
    const pct = document.getElementById('progress-pct')?.textContent;
    expect(status).toBe('SMS Campaign Sent');
    expect(pending).toBe('0');
    expect(label).toBe('2 / 2');
    expect(pct).toBe('100%');
    expect(activity().join(' ')).not.toContain('FAIL');
  });
});

describe('send status polling after the campaign is deleted', () => {
  it('stops polling on a 404 (email and SMS pages)', async () => {
    for (const template of [
      'src/apps/mail/templates/admin/mail/emailcampaign_send/send_status.html',
      'src/apps/mail/templates/admin/mail/sms/campaign/send_status.html',
    ]) {
      fetchMock.mockReset();
      fetchMock.mockResolvedValue(jsonResponse(404, {}));
      open(template, '3');
      await flush();
      const calls = fetchMock.mock.calls.length;
      await vi.advanceTimersByTimeAsync(5000);
      expect(fetchMock.mock.calls.length).toBe(calls);
      vi.clearAllTimers();
      document.body.replaceChildren();
    }
  });
});
