import {describe, expect, it} from 'vitest';

import {GRAND_AWARD_STYLES, resolveWinnersDisplay, WINNERS_DISPLAY_DEFAULTS} from '@/features/events/api';

// The design's Appendix A, cut to the keys Phase 1 ships: the same values the backend pins
// (src/apps/event/tests/services/schedule_display/test_normalize.py).
const APPENDIX_A_PHASE_1 = {
  version: 1,
  heading: 'Winners!',
  show_event_name: true,
  grand: {show: true, style: 'line'},
  award_labels: {},
  tracks: {show: true},
};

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
    });

    expect(resolved).toEqual({...APPENDIX_A_PHASE_1, award_labels: {CAP: 'Typed'}, tracks: {show: false}});
  });

  it('never shares the defaults\' objects', () => {
    const resolved = resolveWinnersDisplay({});
    resolved.grand.style = 'card';
    resolved.award_labels.CAP = 'X';

    expect(WINNERS_DISPLAY_DEFAULTS.grand.style).toBe('line');
    expect(WINNERS_DISPLAY_DEFAULTS.award_labels).toEqual({});
  });
});
