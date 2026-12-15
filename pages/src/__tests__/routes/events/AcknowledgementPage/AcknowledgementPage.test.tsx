import {render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {beforeEach, describe, expect, it, vi} from 'vitest';

import {AcknowledgementPage} from '@/routes/events/AcknowledgementPage/AcknowledgementPage';

const mockUseCMSPage = vi.fn();
const {fetchCMSSponsorsMock} = vi.hoisted(() => ({fetchCMSSponsorsMock: vi.fn()}));

vi.mock('@/features/cms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/cms/api')>()),
  fetchCMSSponsors: fetchCMSSponsorsMock,
}));

vi.mock('@/features/cms/components/page/useCMSPage', () => ({
  useCMSPage: (...args: unknown[]) => mockUseCMSPage(...args),
}));

const cmsPage = {
  slug: 'acknowledgement',
  route: '/acknowledgement',
  title: 'Partners & Sponsors',
  page_css_class: '',
  meta_description: '',
  blocks: [
    {
      block_type: 'rich_text',
      sort_order: 0,
      data: {heading: 'Partners & Sponsors', heading_level: 1, body_html: '<p>Thank you to our sponsors.</p>'},
    },
    {
      block_type: 'sponsor_custom_wall',
      sort_order: 10,
      data: {heading: '2025 Sponsors', years: [2025]},
    },
  ],
};

describe('AcknowledgementPage', () => {
  beforeEach(() => {
    mockUseCMSPage.mockReset();
    fetchCMSSponsorsMock.mockReset();
    fetchCMSSponsorsMock.mockResolvedValue({
      years: [
        {year: 2025, sponsors: [{id: 'id-acme', name: 'Acme Labs', logo_url: 'https://example.com/acme.svg', website: ''}]},
        {year: 2024, sponsors: [{id: 'id-old', name: 'Old Co', logo_url: '', website: ''}]},
      ],
    });
    mockUseCMSPage.mockReturnValue({
      page: cmsPage,
      redirectTo: null,
      loading: false,
      error: null,
      isLivePreview: false,
      retry: vi.fn(),
    });
  });

  it('renders the /acknowledgement CMS page whatever the current path, as in an embed', async () => {
    render(
      <MemoryRouter initialEntries={['/_embed/sponsors']}>
        <AcknowledgementPage />
      </MemoryRouter>,
    );

    expect(mockUseCMSPage).toHaveBeenCalledWith('/acknowledgement', false);
    expect(screen.getByRole('heading', {level: 1, name: 'Partners & Sponsors'})).toBeInTheDocument();
    expect(screen.getByText('Thank you to our sponsors.')).toBeInTheDocument();
    expect(await screen.findByRole('heading', {name: '2025 Sponsors'})).toBeInTheDocument();
    expect(screen.queryByText('Old Co')).toBeNull();
    expect(screen.getByAltText('Acme Labs')).toHaveAttribute('src', 'https://example.com/acme.svg');
  });

  it('has no copy of its own', () => {
    mockUseCMSPage.mockReturnValue({
      page: {...cmsPage, blocks: []},
      redirectTo: null,
      loading: false,
      error: null,
      isLivePreview: false,
      retry: vi.fn(),
    });

    const {container} = render(
      <MemoryRouter>
        <AcknowledgementPage />
      </MemoryRouter>,
    );

    expect(container.textContent).not.toMatch(/i2g@ucmerced\.edu|Become a Sponsor|View Sponsorship Information|generous support/);
  });
});
