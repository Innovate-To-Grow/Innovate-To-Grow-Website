import {describe, expect, it} from 'vitest';

import {normalizeSponsors} from '@/features/cms/components/blocks/showcase/sponsors';

describe('normalizeSponsors', () => {
  it('returns [] for a non-array', () => {
    expect(normalizeSponsors(undefined)).toEqual([]);
    expect(normalizeSponsors('nope')).toEqual([]);
    expect(normalizeSponsors({name: 'Acme'})).toEqual([]);
  });

  it('keeps a non-empty string id and trims name, logo_url and website', () => {
    expect(
      normalizeSponsors([{id: 'abc', name: ' Acme ', logo_url: ' https://x/a.png ', website: ' https://acme.example '}]),
    ).toEqual([{id: 'abc', name: 'Acme', logo_url: 'https://x/a.png', website: 'https://acme.example'}]);
  });

  it('omits the id key when the id is missing, empty or not a string', () => {
    const result = normalizeSponsors([{name: 'A'}, {id: '', name: 'B'}, {id: 7, name: 'C'}]);
    expect(result.map((sponsor) => sponsor.name)).toEqual(['A', 'B', 'C']);
    for (const sponsor of result) expect(sponsor).not.toHaveProperty('id');
  });

  it('drops entries without a usable name and non-object entries', () => {
    const result = normalizeSponsors([null, 3, 'x', {name: '   '}, {name: 5}, {id: 'k', name: 'Keep'}]);
    expect(result).toEqual([{id: 'k', name: 'Keep', logo_url: undefined, website: undefined}]);
  });

  it('turns non-string logo_url and website into undefined', () => {
    expect(normalizeSponsors([{name: 'A', logo_url: 1, website: null}])).toEqual([
      {name: 'A', logo_url: undefined, website: undefined},
    ]);
  });
});
