import {cleanup, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import type {CMSSponsorsResponse} from '@/features/cms/api';

const {fetchCMSSponsorsMock} = vi.hoisted(() => ({fetchCMSSponsorsMock: vi.fn()}));

vi.mock('@/features/cms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/cms/api')>()),
  fetchCMSSponsors: fetchCMSSponsorsMock,
}));

import {SponsorWallBlock} from '@/features/cms/components/blocks/showcase/SponsorWallBlock';

const RESPONSE: CMSSponsorsResponse = {
  years: [
    {
      year: 2025,
      sponsors: [
        {id: 'id-acme', name: 'Acme', logo_url: 'https://example.com/acme.png', website: 'https://acme.example'},
        {id: 'id-beta', name: 'beta Corp', logo_url: '', website: ''},
      ],
    },
    {year: 2024, sponsors: [{id: 'id-gamma', name: 'Gamma', logo_url: '', website: 'https://gamma.example'}]},
  ],
};

function yearTitles(container: HTMLElement) {
  return Array.from(container.querySelectorAll('.cms-sponsor-year-title')).map((el) => el.textContent);
}

describe('SponsorWallBlock', () => {
  beforeEach(() => {
    fetchCMSSponsorsMock.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it('renders one section per year, newest first, under level-2 titles without a heading', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorWallBlock data={{}} />);

    await waitFor(() => expect(container.querySelector('.cms-sponsor-wall')).not.toBeNull());
    expect(fetchCMSSponsorsMock).toHaveBeenCalledTimes(1);
    expect(yearTitles(container)).toEqual(['2025 Sponsors', '2024 Sponsors']);
    expect(container.querySelectorAll('h2.cms-sponsor-year-title.itg-section-title')).toHaveLength(2);
    expect(container.querySelector('.cms-sponsor-wall-heading')).toBeNull();

    const sections = container.querySelectorAll('section.cms-sponsor-year');
    const firstNames = Array.from(sections[0].querySelectorAll('.cms-sponsor-name')).map((el) => el.textContent);
    expect(firstNames).toEqual(['Acme', 'beta Corp']);
    expect(sections[1].querySelector('.cms-sponsor-name')?.textContent).toBe('Gamma');
  });

  it('renders the custom year format and permits hiding year headings', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container, rerender} = render(<SponsorWallBlock data={{year_heading: 'Partners of {year}'}} />);
    await screen.findByText('Partners of 2025');
    expect(yearTitles(container)).toEqual(['Partners of 2025', 'Partners of 2024']);
    rerender(<SponsorWallBlock data={{year_heading: ''}} />);
    expect(yearTitles(container)).toEqual([]);
    expect(screen.getByText('Acme')).toBeInTheDocument();
  });

  it('renders the heading once and demotes year titles to h3', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorWallBlock data={{heading: ' Our Sponsors '}} />);

    const heading = await screen.findByRole('heading', {level: 2, name: 'Our Sponsors'});
    expect(heading).toHaveClass('cms-sponsor-wall-heading', 'itg-section-title');
    expect(container.querySelectorAll('h2')).toHaveLength(1);
    expect(container.querySelectorAll('h3.cms-sponsor-year-title.itg-subsection-title')).toHaveLength(2);
  });

  it('renders logos, placeholders and safe links like the sponsor year grid', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorWallBlock data={{}} />);

    await waitFor(() => expect(container.querySelector('.cms-sponsor-wall')).not.toBeNull());
    const img = container.querySelector('img.cms-sponsor-logo');
    expect(img?.getAttribute('src')).toBe('https://example.com/acme.png');
    expect(img?.getAttribute('alt')).toBe('Acme');

    const placeholders = Array.from(container.querySelectorAll('.cms-sponsor-card-placeholder'));
    expect(placeholders.map((el) => el.textContent)).toEqual(['B', 'G']);

    const links = Array.from(container.querySelectorAll('a.cms-sponsor-card'));
    expect(links.map((el) => el.getAttribute('href'))).toEqual(['https://acme.example', 'https://gamma.example']);
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer');
    expect(container.querySelectorAll('div.cms-sponsor-card')).toHaveLength(1);
  });

  it('drops logo-less sponsors and emptied years when show_without_logo is false', async () => {
    fetchCMSSponsorsMock.mockResolvedValue(RESPONSE);
    const {container} = render(<SponsorWallBlock data={{show_without_logo: false}} />);

    await waitFor(() => expect(container.querySelector('.cms-sponsor-wall')).not.toBeNull());
    expect(yearTitles(container)).toEqual(['2025 Sponsors']);
    expect(container.querySelectorAll('.cms-sponsor-name')).toHaveLength(1);
    expect(container.querySelector('.cms-sponsor-card-placeholder')).toBeNull();
  });

  it('renders nothing when no year has a logo and show_without_logo is false', async () => {
    fetchCMSSponsorsMock.mockResolvedValue({
      years: [{year: 2024, sponsors: [{name: 'Gamma', logo_url: '', website: ''}]}],
    });
    const {container} = render(<SponsorWallBlock data={{show_without_logo: false}} />);

    await waitFor(() => expect(fetchCMSSponsorsMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing while loading', () => {
    fetchCMSSponsorsMock.mockReturnValue(new Promise(() => {}));
    const {container} = render(<SponsorWallBlock data={{heading: 'Sponsors'}} />);
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing when there are no years', async () => {
    fetchCMSSponsorsMock.mockResolvedValue({years: []});
    const {container} = render(<SponsorWallBlock data={{heading: 'Sponsors'}} />);

    await waitFor(() => expect(fetchCMSSponsorsMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing for a malformed response', async () => {
    fetchCMSSponsorsMock.mockResolvedValue({years: 'nope'});
    const {container} = render(<SponsorWallBlock data={{}} />);

    await waitFor(() => expect(fetchCMSSponsorsMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing (and does not throw) when the request fails', async () => {
    fetchCMSSponsorsMock.mockRejectedValue(new Error('boom'));
    const {container} = render(<SponsorWallBlock data={{heading: 'Sponsors'}} />);

    await waitFor(() => expect(fetchCMSSponsorsMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.firstChild).toBeNull();
  });

  it('aborts the request on unmount', () => {
    fetchCMSSponsorsMock.mockReturnValue(new Promise(() => {}));
    const {unmount} = render(<SponsorWallBlock data={{}} />);
    const signal = fetchCMSSponsorsMock.mock.calls[0][0] as AbortSignal;

    expect(signal.aborted).toBe(false);
    unmount();
    expect(signal.aborted).toBe(true);
  });
});
