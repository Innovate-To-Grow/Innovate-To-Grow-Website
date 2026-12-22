export interface SponsorYearSponsor {
  /** The sponsor record's id (from `GET /cms/sponsors/`). */
  id?: string;
  name: string;
  logo_url?: string;
  website?: string;
}

/** Keep entries with a non-empty string name; trim name, logo_url and website. */
export function normalizeSponsors(sponsors: SponsorYearSponsor[] | unknown): SponsorYearSponsor[] {
  if (!Array.isArray(sponsors)) {
    return [];
  }

  const result: SponsorYearSponsor[] = [];
  for (const sponsor of sponsors) {
    if (!sponsor || typeof sponsor !== 'object') continue;
    const candidate = sponsor as Partial<SponsorYearSponsor>;
    const name = typeof candidate.name === 'string' ? candidate.name.trim() : '';
    if (!name) continue;
    result.push({
      ...(typeof candidate.id === 'string' && candidate.id ? {id: candidate.id} : {}),
      name,
      logo_url: typeof candidate.logo_url === 'string' ? candidate.logo_url.trim() : undefined,
      website: typeof candidate.website === 'string' ? candidate.website.trim() : undefined,
    });
  }
  return result;
}
