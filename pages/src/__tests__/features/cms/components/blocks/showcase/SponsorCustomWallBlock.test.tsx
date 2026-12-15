import {cleanup, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import type {CMSSponsorsResponse} from '@/features/cms/api';

const {fetchCMSSponsorsMock} = vi.hoisted(() => ({fetchCMSSponsorsMock: vi.fn()}));

vi.mock('@/features/cms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/cms/api')>()),
  fetchCMSSponsors: fetchCMSSponsorsMock,
}));

import {SponsorCustomWallBlock} from '@/features/cms/components/blocks/showcase/SponsorCustomWallBlock';

const RESPONSE: CMSSponsorsResponse = {
  years: [
    {
      year: 2025,
      sponsors: [
        {id: 'id-acme', name: 'Acme', logo_url: 'https://example.com/acme.png', website: 'https://acme.example'},
        {id: 'id-beta', name: 'beta Corp', logo_url: '', website: ''},
        {id: 'id-zeta', name: 'Zeta', logo_url: 'https://example.com/zeta.png', website: ''},
      ],
    },
    {
      year: 2024,
      sponsors: [
        {id: 'id-acme', name: 'Acme', logo_url: 'https://example.com/acme.png', website: 'https://acme.example'},
        {id: 'id-gamma', name: 'Gamma', logo_url: '', website: 'https://gamma.example'},
        {id: 'id-alpha', name: 'alpha Inc', logo_url: 'https://example.com/alpha.png', website: ''},
      ],
    },
  ],
};

function names(container: HTMLElement) {
  return Array.from(container.querySelectorAll('.cms-sponsor-name')).map((el) => el.textContent);
}

async function renderLoaded(data: Parameters<typeof SponsorCustomWallBlock>[0]['data']) {
  const result = render(<SponsorCustomWallBlock data={data} />);
  await waitFor(() => expect(result.container.querySelector('.cms-sponsor-year')).not.toBeNull());
  return result;
}

async function expectRendersNothing(container: HTMLElement) {
  await waitFor(() => expect(fetchCMSSponsorsMock).toHaveBeenCalled());
  await Promise.resolve();
  await Promise.resolve();
  expect(container.firstChild).toBeNull();
}

describe('SponsorCustomWallBlock', () => {
  beforeEach(() => {
    fetchCMSSponsorsMock.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it('renders nothing when nothing is picked', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorCustomWallBlock data={{heading: 'Sponsors'}} />);
    await expectRendersNothing(container);
  });

  it('renders nothing while loading', () => {
    fetchCMSSponsorsMock.mockReturnValue(new Promise(() => {}));
    const {container} = render(<SponsorCustomWallBlock data={{years: [2025]}} />);
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing for an empty response', async () => {
    fetchCMSSponsorsMock.mockResolvedValue({years: []});
    const {container} = render(<SponsorCustomWallBlock data={{years: [2025], sponsor_ids: ['id-acme']}} />);
    await expectRendersNothing(container);
  });

  it('renders nothing (and does not throw) when the request fails', async () => {
    fetchCMSSponsorsMock.mockRejectedValue(new Error('boom'));
    const {container} = render(<SponsorCustomWallBlock data={{years: [2025]}} />);
    await expectRendersNothing(container);
  });

  it('renders nothing when only unknown ids are picked', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorCustomWallBlock data={{sponsor_ids: ['missing']}} />);
    await expectRendersNothing(container);
  });

  it('renders nothing when show_without_logo is false and no picked sponsor has a logo', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(
      <SponsorCustomWallBlock data={{sponsor_ids: ['id-beta', 'id-gamma'], show_without_logo: false}} />,
    );
    await expectRendersNothing(container);
  });

  it('renders one A-Z grid of whole years plus single sponsors, each once', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = await renderLoaded({years: ['2025'], sponsor_ids: ['id-acme', 'id-gamma', 'unknown']});

    expect(fetchCMSSponsorsMock).toHaveBeenCalledTimes(1);
    expect(container.querySelectorAll('section.cms-sponsor-year')).toHaveLength(1);
    expect(container.querySelectorAll('.cms-sponsor-year-grid')).toHaveLength(1);
    expect(names(container)).toEqual(['Acme', 'beta Corp', 'Gamma', 'Zeta']);
  });

  it('dedups a sponsor listed in two picked years', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = await renderLoaded({years: [2025, 2024]});
    expect(names(container)).toEqual(['Acme', 'alpha Inc', 'beta Corp', 'Gamma', 'Zeta']);
  });

  it('renders the trimmed heading as a level-2 sponsor title', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorCustomWallBlock data={{heading: '  Our Partners  ', years: [2024]}} />);

    const heading = await screen.findByRole('heading', {level: 2, name: 'Our Partners'});
    expect(heading).toHaveClass('cms-sponsor-year-title', 'itg-section-title');
    expect(container.querySelectorAll('h2.cms-sponsor-year-title')).toHaveLength(1);
  });

  it('renders no title when the heading is blank or missing', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = await renderLoaded({heading: '   ', years: [2024]});
    expect(container.querySelector('.cms-sponsor-year-title')).toBeNull();
    cleanup();

    const second = await renderLoaded({years: [2024]});
    expect(second.container.querySelector('h2')).toBeNull();
  });

  it('drops logo-less sponsors when show_without_logo is false', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = await renderLoaded({years: [2025, 2024], show_without_logo: false});
    expect(names(container)).toEqual(['Acme', 'alpha Inc', 'Zeta']);
    expect(container.querySelector('.cms-sponsor-card-placeholder')).toBeNull();
  });

  it('renders logos, first-letter placeholders and safe website links', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = await renderLoaded({sponsor_ids: ['id-acme', 'id-beta', 'id-gamma']});

    const img = container.querySelector('img.cms-sponsor-logo');
    expect(img?.getAttribute('src')).toBe('https://example.com/acme.png');
    expect(img?.getAttribute('alt')).toBe('Acme');

    const placeholders = Array.from(container.querySelectorAll('.cms-sponsor-card-placeholder'));
    expect(placeholders.map((el) => el.textContent)).toEqual(['B', 'G']);

    const links = Array.from(container.querySelectorAll('a.cms-sponsor-card'));
    expect(links.map((el) => el.getAttribute('href'))).toEqual(['https://acme.example', 'https://gamma.example']);
    expect(links[0].getAttribute('target')).toBe('_blank');
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer');
    expect(container.querySelectorAll('div.cms-sponsor-card')).toHaveLength(1);
  });

  it('aborts the request on unmount', () => {
    fetchCMSSponsorsMock.mockReturnValue(new Promise(() => {}));
    const {unmount} = render(<SponsorCustomWallBlock data={{years: [2025]}} />);
    const signal = fetchCMSSponsorsMock.mock.calls[0][0] as AbortSignal;

    expect(signal.aborted).toBe(false);
    unmount();
    expect(signal.aborted).toBe(true);
  });
});
