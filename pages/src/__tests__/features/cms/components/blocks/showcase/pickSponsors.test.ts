import {describe, expect, it} from 'vitest';

import type {CMSSponsorsResponse} from '@/features/cms/api';
import {pickSponsors} from '@/features/cms/components/blocks/showcase/pickSponsors';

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

describe('pickSponsors', () => {
  it('returns [] without a response or with a malformed one', () => {
    expect(pickSponsors(null, {years: [2025]})).toEqual([]);
    expect(pickSponsors({years: 'nope'} as unknown as CMSSponsorsResponse, {years: [2025]})).toEqual([]);
  });

  it('returns [] when nothing is picked', () => {
    expect(pickSponsors(RESPONSE, undefined)).toEqual([]);
    expect(pickSponsors(RESPONSE, {})).toEqual([]);
    expect(pickSponsors(RESPONSE, {years: [], sponsor_ids: []})).toEqual([]);
  });

  it('ignores non-array years and sponsor_ids', () => {
    const data = {years: 2025, sponsor_ids: 'id-acme'} as unknown as Parameters<typeof pickSponsors>[1];
    expect(pickSponsors(RESPONSE, data)).toEqual([]);
  });

  it('picks every sponsor of a whole year, given as a number or a string', () => {
    const expected = ['Acme', 'beta Corp', 'Zeta'];
    expect(pickSponsors(RESPONSE, {years: [2025]}).map((s) => s.name)).toEqual(expected);
    expect(pickSponsors(RESPONSE, {years: ['2025']}).map((s) => s.name)).toEqual(expected);
    expect(pickSponsors(RESPONSE, {years: [' 2025 ']}).map((s) => s.name)).toEqual(expected);
  });

  it('picks single sponsors across years and ignores unknown ids', () => {
    const picked = pickSponsors(RESPONSE, {sponsor_ids: ['id-gamma', 'id-zeta', 'no-such-id']});
    expect(picked.map((s) => s.id)).toEqual(['id-gamma', 'id-zeta']);
  });

  it('lists a sponsor once when it is in two picked years or picked both ways', () => {
    const picked = pickSponsors(RESPONSE, {years: [2025, 2024], sponsor_ids: ['id-acme', 'id-gamma']});
    expect(picked.map((s) => s.name)).toEqual(['Acme', 'alpha Inc', 'beta Corp', 'Gamma', 'Zeta']);
  });

  it('sorts A to Z ignoring case', () => {
    const picked = pickSponsors(RESPONSE, {sponsor_ids: ['id-zeta', 'id-beta', 'id-alpha', 'id-acme']});
    expect(picked.map((s) => s.name)).toEqual(['Acme', 'alpha Inc', 'beta Corp', 'Zeta']);
  });

  it('drops logo-less sponsors only when show_without_logo is false', () => {
    expect(pickSponsors(RESPONSE, {years: [2025], show_without_logo: false}).map((s) => s.name)).toEqual([
      'Acme',
      'Zeta',
    ]);
    expect(pickSponsors(RESPONSE, {years: [2025], show_without_logo: true})).toHaveLength(3);
  });

  it('skips sponsors without an id and malformed year entries', () => {
    const response = {
      years: [
        null,
        {year: {}, sponsors: [{id: 'id-x', name: 'X', logo_url: '', website: ''}]},
        {year: 2023, sponsors: [{name: 'No Id', logo_url: '', website: ''}, {id: 'id-y', name: 'Y', logo_url: '', website: ''}]},
      ],
    } as unknown as CMSSponsorsResponse;
    expect(pickSponsors(response, {years: [2023], sponsor_ids: ['id-x']}).map((s) => s.name)).toEqual(['Y']);
  });
});
