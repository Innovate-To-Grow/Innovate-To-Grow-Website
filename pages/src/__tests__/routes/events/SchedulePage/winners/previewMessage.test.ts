import {describe, expect, it} from 'vitest';

import {parseWinnersPreviewMessage} from '@/routes/events/SchedulePage/winners/previewMessage';

const NONCE = 'n-1';
const message = (overrides: Record<string, unknown> = {}) => ({
  type: 'schedule-winners-preview',
  nonce: NONCE,
  seq: 1,
  payload: {event: {id: 's', name: 'Fall'}, show_winners: true, grand_winners: [], sections: [], winners_display: {}},
  ...overrides,
});

describe('parseWinnersPreviewMessage', () => {
  it.each([
    ['no data', null],
    ['an array', []],
    ['another type', message({type: 'cms-block-preview'})],
    ['a wrong nonce', message({nonce: 'other'})],
    ['a missing seq', message({seq: undefined})],
    ['an infinite seq', message({seq: Infinity})],
    ['a payload that is not an object', message({payload: 'x'})],
  ])('rejects %s', (_label, data) => {
    expect(parseWinnersPreviewMessage(data, NONCE)).toBeNull();
  });

  it('rejects everything when the page has no nonce', () => {
    expect(parseWinnersPreviewMessage(message({nonce: ''}), '')).toBeNull();
  });

  it('reads the payload defensively', () => {
    const parsed = parseWinnersPreviewMessage(
      message({
        seq: 7,
        payload: {
          event: {id: 12, name: ['not text']},
          show_winners: 'yes',
          grand_winners: [
            {section: 'CAP', winner: 'CAP-1: A', award: 'Prize'},
            {section: 'CSE', winner: ''},
            'junk',
            {section: 'CEE', winner: 'CEE-2: B', award: 5},
          ],
          sections: [
            {id: 's1', code: 'CAP', label: 'Capstone', display_order: 'x', tracks: [{id: 't', track_number: 2, winner: 'W'}, 4]},
            null,
          ],
          winners_display: {grand: {style: 'card'}},
        },
      }),
      NONCE,
    );

    expect(parsed).toEqual({
      seq: 7,
      payload: {
        event: {id: '12', name: ''},
        show_winners: false,
        grand_winners: [
          {section: 'CAP', winner: 'CAP-1: A', award: 'Prize'},
          {section: 'CEE', winner: 'CEE-2: B', award: '5'},
        ],
        sections: [
          {
            id: 's1',
            code: 'CAP',
            label: 'Capstone',
            display_order: 0,
            tracks: [{id: 't', track_number: 2, topic: '', winner: 'W'}],
          },
        ],
        winners_display: {grand: {style: 'card'}},
      },
    });
  });
});
