import { useEffect, useState } from 'react';
import { fetchCMSSponsors, type CMSSponsorsResponse } from '@/features/cms/api';
import { SponsorYearSection } from './SponsorYearSection';
import { normalizeSponsors, type SponsorYearSponsor } from './sponsors';

export interface SponsorWallBlockData {
  heading?: string;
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
  const [response, setResponse] = useState<CMSSponsorsResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchCMSSponsors(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setResponse(result);
      })
      .catch(() => {
        // Loading or failed: the wall simply renders nothing.
      });
    return () => controller.abort();
  }, []);

  const heading = typeof data?.heading === 'string' ? data.heading.trim() : '';
  const years = toWallYears(response, data?.show_without_logo !== false);

  if (years.length === 0) {
    return null;
  }

  return (
    <section className="cms-sponsor-wall">
      {heading && <h2 className="cms-sponsor-wall-heading itg-section-title">{heading}</h2>}
      {years.map(({ year, sponsors }) => (
        <SponsorYearSection
          key={year}
          year={year}
          sponsors={sponsors}
          titleLevel={heading ? 3 : 2}
        />
      ))}
    </section>
  );
};
