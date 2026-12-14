import { SponsorYearSection } from './SponsorYearSection';
import { normalizeSponsors, type SponsorYearSponsor } from './sponsors';

export type { SponsorYearSponsor } from './sponsors';

export interface SponsorYearBlockData {
  year: string;
  sponsors: SponsorYearSponsor[];
}

export const SponsorYearBlock = ({ data }: { data: SponsorYearBlockData }) => {
  const year = typeof data?.year === 'string' ? data.year.trim() : '';
  const sponsors = normalizeSponsors(data?.sponsors);

  if (!year || sponsors.length === 0) {
    return null;
  }

  return <SponsorYearSection year={year} sponsors={sponsors} />;
};
