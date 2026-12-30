import type { CMSSponsorsResponse } from '@/features/cms/api';
import { SponsorSection } from './SponsorSection';
import { normalizeSponsors, type SponsorYearSponsor } from './sponsors';
import { useSponsorWall } from './useSponsorWall';

export interface SponsorWallBlockData {
  heading?: string;
  year_heading?: string;
  /** Defaults to true: sponsors without a logo get a first-letter placeholder card. */
  show_without_logo?: boolean;
}

interface SponsorWallYear {
  year: string;
  sponsors: SponsorYearSponsor[];
}

function toWallYears(response: CMSSponsorsResponse | null, showWithoutLogo: boolean): SponsorWallYear[] {
  if (!response || !Array.isArray(response.years)) return [];
  const years: SponsorWallYear[] = [];
  for (const entry of response.years) {
    if (!entry || (typeof entry.year !== 'number' && typeof entry.year !== 'string')) continue;
    const year = String(entry.year).trim();
    let sponsors = normalizeSponsors(entry.sponsors);
    if (!showWithoutLogo) sponsors = sponsors.filter((sponsor) => Boolean(sponsor.logo_url));
    if (year && sponsors.length > 0) years.push({ year, sponsors });
  }
  return years;
}

/** Every sponsor, grouped by year (newest first), from the sponsor records rather than block data. */
export const SponsorWallBlock = ({ data }: { data: SponsorWallBlockData }) => {
  const response = useSponsorWall();
  const heading = typeof data?.heading === 'string' ? data.heading.trim() : '';
  const yearHeading = typeof data?.year_heading === 'string' ? data.year_heading.trim() : '{year} Sponsors';
  const years = toWallYears(response, data?.show_without_logo !== false);

  if (years.length === 0) {
    return null;
  }

  return (
    <section className="cms-sponsor-wall">
      {heading && <h2 className="cms-sponsor-wall-heading itg-section-title">{heading}</h2>}
      {years.map(({ year, sponsors }) => (
        <SponsorSection
          key={year}
          title={yearHeading.replaceAll('{year}', () => year)}
          sponsors={sponsors}
          titleLevel={heading ? 3 : 2}
        />
      ))}
    </section>
  );
};
