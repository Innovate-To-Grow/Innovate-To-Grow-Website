import type { CMSSponsorsResponse } from '@/features/cms/api';
import type { SponsorCustomWallBlockData } from './SponsorCustomWallBlock';
import { normalizeSponsors, type SponsorYearSponsor } from './sponsors';

type WallYear = CMSSponsorsResponse['years'][number];

function isWallYear(entry: unknown): entry is WallYear {
  if (!entry || typeof entry !== 'object') return false;
  const year = (entry as { year?: unknown }).year;
  return typeof year === 'number' || typeof year === 'string';
}

function pickedYears(data: SponsorCustomWallBlockData | undefined): Set<string> {
  return new Set((Array.isArray(data?.years) ? data.years : []).map((year) => String(year).trim()));
}

function pickedIds(data: SponsorCustomWallBlockData | undefined): Set<string> {
  return new Set(Array.isArray(data?.sponsor_ids) ? data.sponsor_ids : []);
}

/** The picked years' sponsors plus the picked sponsors, each once, A to Z. */
export function pickSponsors(
  response: CMSSponsorsResponse | null,
  data: SponsorCustomWallBlockData | undefined,
): SponsorYearSponsor[] {
  if (!response || !Array.isArray(response.years)) return [];
  const years = pickedYears(data);
  const ids = pickedIds(data);
  const picked = new Map<string, SponsorYearSponsor>();
  for (const entry of response.years.filter(isWallYear)) {
    const wholeYear = years.has(String(entry.year).trim());
    for (const sponsor of normalizeSponsors(entry.sponsors)) {
      if (sponsor.id && !picked.has(sponsor.id) && (wholeYear || ids.has(sponsor.id))) {
        picked.set(sponsor.id, sponsor);
      }
    }
  }
  const showWithoutLogo = data?.show_without_logo !== false;
  return Array.from(picked.values())
    .filter((sponsor) => showWithoutLogo || Boolean(sponsor.logo_url))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
}
