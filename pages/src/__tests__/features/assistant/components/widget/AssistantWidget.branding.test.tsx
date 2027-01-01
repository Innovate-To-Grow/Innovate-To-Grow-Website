import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {LayoutContext} from '@/hooks/useLayout';
import {testSite} from '@/__tests__/features/layout/components/fixtures/siteFixture';
import {DEFAULT_ASSISTANT_CONFIG, fetchAssistantConfig} from '@/features/assistant/api';
import {AssistantWidget} from '@/features/assistant/components/widget/AssistantWidget';

vi.mock('@/features/assistant/api', async importOriginal => ({
  ...await importOriginal<typeof import('@/features/assistant/api')>(),
  fetchAssistantConfig: vi.fn(),
}));

describe('AssistantWidget branding', () => {
  afterEach(cleanup);

  it('keeps valid questions and ignores malformed entries from older servers', async () => {
    vi.mocked(fetchAssistantConfig).mockResolvedValue({
      ...DEFAULT_ASSISTANT_CONFIG,
      starter_questions: JSON.parse('["About {site_name}", null, 12, {}, "Another question"]'),
    });
    render(<AssistantWidget />);
    fireEvent.click(screen.getByRole('button', {name: /open chat assistant/i}));
    expect(await screen.findByRole('button', {name: 'About Innovate to Grow'})).toBeVisible();
    expect(screen.getByRole('button', {name: 'Another question'})).toBeVisible();
    expect(screen.queryByRole('button', {name: '12'})).not.toBeInTheDocument();
  });

  it('still opens when the server sends null instead of the greeting and questions', async () => {
    vi.mocked(fetchAssistantConfig).mockResolvedValue({
      ...DEFAULT_ASSISTANT_CONFIG,
      ...JSON.parse('{"welcome_message":null,"starter_questions":null}'),
    });
    render(<AssistantWidget />);
    fireEvent.click(screen.getByRole('button', {name: /open chat assistant/i}));
    expect(await screen.findByRole('dialog')).toBeVisible();
    expect(screen.queryByRole('button', {name: 'What is Innovate to Grow?'})).not.toBeInTheDocument();
  });

  it('uses the CMS name in the heading and expands only explicit placeholders in assistant settings', async () => {
    const site = {...testSite, site_name: 'Design $& Build'};
    vi.mocked(fetchAssistantConfig).mockResolvedValue({
      ...DEFAULT_ASSISTANT_CONFIG, welcome_message: 'Welcome to {site_name}', starter_questions: ['What is {site_name}?', 'About us'],
    });
    render(
      <LayoutContext.Provider value={{state: 'ready', site, menus: [], footer: null, error: null}}>
        <AssistantWidget />
      </LayoutContext.Provider>,
    );
    fireEvent.click(screen.getByRole('button', {name: /open chat assistant/i}));
    expect(screen.getByRole('heading', {name: 'Ask Design $& Build'})).toBeVisible();
    expect(await screen.findByText('Welcome to Design $& Build')).toBeVisible();
    expect(screen.getByRole('button', {name: 'What is Design $& Build?'})).toBeVisible();
    expect(screen.getByRole('button', {name: 'About us'})).toBeVisible();
  });
});
