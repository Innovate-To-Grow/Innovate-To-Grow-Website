import {describe, expect, it} from 'vitest';

import {
  GRAND_AWARD_STYLES,
  resolveWinnersDisplay,
  WINNERS_CUSTOM_HTML_MAX_BLOCKS,
  WINNERS_CUSTOM_HTML_POSITIONS,
  WINNERS_DISPLAY_DEFAULTS,
  WINNERS_TEXT_SIZE_TARGETS,
  WINNERS_TEXT_SIZES,
} from '@/features/events/api';

const DEFAULT_SIZES = {heading: 'default', grand_label: 'default', grand_winner: 'default', track: 'default'};

// The design's Appendix A, cut to the keys Phase 1 ships, plus the custom HTML blocks and text sizes added since: the
// same values the backend pins (src/apps/event/tests/services/schedule_display/test_normalize.py).
const APPENDIX_A_PHASE_1 = {
  version: 1,
  heading: 'Winners!',
  show_event_name: true,
  grand: {show: true, style: 'line'},
  award_labels: {},
  tracks: {show: true},
  custom_html: [],
  sizes: DEFAULT_SIZES,
};

const block = (fields: Record<string, unknown> = {}) => ({
  id: 'thanks',
  position: 'end_of_section',
  html: '<p>Thank you!</p>',
  enabled: true,
  ...fields,
});

describe('winners display settings', () => {
  it('defaults to today\'s look, the same as the backend', () => {
    expect(WINNERS_DISPLAY_DEFAULTS).toEqual(APPENDIX_A_PHASE_1);
    expect(GRAND_AWARD_STYLES).toEqual(['line', 'large', 'card']);
  });

  it.each([undefined, null, [], 'card', 7, {grand: 'card'}])('reads %j from an older backend as the defaults', (raw) => {
    expect(resolveWinnersDisplay(raw)).toEqual(APPENDIX_A_PHASE_1);
  });

  it('keeps valid values', () => {
    const raw = {
      version: 1,
      heading: 'Champions',
      show_event_name: false,
      grand: {show: false, style: 'card'},
      award_labels: {CAP: 'TriCal Engineering Award'},
      tracks: {show: false},
      custom_html: [block(), block({id: 'logos', position: 'before_heading', enabled: false})],
      sizes: {heading: 'large', grand_label: 'small', grand_winner: 'extra_large', track: 'default'},
    };

    expect(resolveWinnersDisplay(raw)).toEqual(raw);
  });

  it('falls back to the default of each invalid value only', () => {
    const resolved = resolveWinnersDisplay({
      heading: '   ',
      show_event_name: 'no',
      grand: {show: 1, style: 'hero'},
      award_labels: {cap: '  Typed  ', CSE: ' ', ENGSL: 3},
      tracks: {show: false},
      custom_html: 'not a list',
    });

    expect(resolved).toEqual({...APPENDIX_A_PHASE_1, award_labels: {CAP: 'Typed'}, tracks: {show: false}});
  });

  it('never shares the defaults\' objects', () => {
    const resolved = resolveWinnersDisplay({});
    resolved.grand.style = 'card';
    resolved.award_labels.CAP = 'X';
    resolved.custom_html.push(block() as never);
    resolved.sizes.heading = 'large';

    expect(WINNERS_DISPLAY_DEFAULTS.grand.style).toBe('line');
    expect(WINNERS_DISPLAY_DEFAULTS.award_labels).toEqual({});
    expect(WINNERS_DISPLAY_DEFAULTS.custom_html).toEqual([]);
    expect(WINNERS_DISPLAY_DEFAULTS.sizes).toEqual(DEFAULT_SIZES);
  });
});

describe('text sizes', () => {
  it('names the four parts and four sizes like the backend, default everywhere by default', () => {
    expect(WINNERS_TEXT_SIZE_TARGETS).toEqual(['heading', 'grand_label', 'grand_winner', 'track']);
    expect(WINNERS_TEXT_SIZES).toEqual(['small', 'default', 'large', 'extra_large']);
    expect(WINNERS_DISPLAY_DEFAULTS.sizes).toEqual(DEFAULT_SIZES);
  });

  it.each([undefined, null, [], 'large', 3, {}])('reads sizes %j as default everywhere', (sizes) => {
    expect(resolveWinnersDisplay({sizes}).sizes).toEqual(DEFAULT_SIZES);
  });

  it.each([...WINNERS_TEXT_SIZES])('keeps %s for every part', (size) => {
    const sizes = {heading: size, grand_label: size, grand_winner: size, track: size};

    expect(resolveWinnersDisplay({sizes}).sizes).toEqual(sizes);
  });

  it('falls back to default for each invalid size only, dropping unknown parts, like the backend', () => {
    const sizes = {heading: 'huge', grand_label: 'LARGE', grand_winner: 1.5, track: 'small', footer: 'large'};

    expect(resolveWinnersDisplay({sizes}).sizes).toEqual({...DEFAULT_SIZES, track: 'small'});
  });
});

describe('custom HTML blocks', () => {
  it('names the six positions in the order they render, like the backend', () => {
    expect(WINNERS_CUSTOM_HTML_POSITIONS).toEqual([
      'before_heading',
      'after_heading',
      'after_grand_awards',
      'between_grand_and_tracks',
      'after_track_winners',
      'end_of_section',
    ]);
  });

  it('drops blocks with an unknown position or HTML that is not text, keeping the rest in order', () => {
    const resolved = resolveWinnersDisplay({
      custom_html: [
        'junk',
        block({id: 'a', position: 'sidebar'}),
        block({id: 'b', html: null}),
        block({id: 'c', position: 'after_heading'}),
        block({id: 'd'}),
      ],
    });

    expect(resolved.custom_html.map((item) => item.id)).toEqual(['c', 'd']);
  });

  it('names a block without an id, and shows it when enabled is missing or true only, like the backend', () => {
    const resolved = resolveWinnersDisplay({custom_html: [{position: 'after_heading', html: '<p>Hi</p>'}]});
    const flags = [true, false, 'false', 0, 'true', null, undefined].map((enabled) => block({enabled}));
    const enabled = resolveWinnersDisplay({custom_html: flags}).custom_html.map((item) => item.enabled);

    expect(resolved.custom_html).toEqual([{id: 'block-1', position: 'after_heading', html: '<p>Hi</p>', enabled: true}]);
    expect(enabled).toEqual([true, false, false, false, false, true, true]);
  });

  it('keeps at most ten blocks, as the backend does', () => {
    const many = Array.from({length: 12}, (_, index) => block({id: `b${index}`}));

    const resolved = resolveWinnersDisplay({custom_html: many});

    expect(WINNERS_CUSTOM_HTML_MAX_BLOCKS).toBe(10);
    expect(resolved.custom_html.map((item) => item.id)).toEqual(many.slice(0, 10).map((item) => item.id));
  });
});
