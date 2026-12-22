import { pickSponsors } from './pickSponsors';
import { SponsorSection } from './SponsorSection';
import { useSponsorWall } from './useSponsorWall';

export interface SponsorCustomWallBlockData {
  /** Shown above the grid; no title when empty. */
  heading?: string;
  /** Defaults to true: sponsors without a logo get a first-letter placeholder card. */
  show_without_logo?: boolean;
  /** Whole years of the sponsor wall: every sponsor listed under them, including ones added later. */
  years?: Array<number | string>;
  /** Single sponsors, by sponsor record id. */
  sponsor_ids?: string[];
}

/** A sponsor grid of hand-picked years and sponsors, from the sponsor records (CMS > Sponsors). */
export const SponsorCustomWallBlock = ({ data }: { data: SponsorCustomWallBlockData }) => {
  const response = useSponsorWall();
  const sponsors = pickSponsors(response, data);

  if (sponsors.length === 0) {
    return null;
  }

  const heading = typeof data?.heading === 'string' ? data.heading.trim() : '';
  return <SponsorSection title={heading} sponsors={sponsors} />;
};
