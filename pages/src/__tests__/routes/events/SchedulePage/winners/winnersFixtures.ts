import {resolveWinnersDisplay, type WinnersDisplay} from '@/features/events/api';
import type {WinnerSection, WinnersData} from '@/routes/events/SchedulePage/winners/winnersModel';

/** The winners part of a schedule: a named CAP award, a CSE award the sheet left blank, and a class with no default. */
export function winnersData(overrides: Partial<WinnersData> = {}): WinnersData {
  return {
    event: {id: 'schedule-fall', name: '2026 Fall I2G Event'},
    show_winners: true,
    grand_winners: [
      {section: 'CAP', winner: 'CAP-202: Once Upon a Spine', award: 'TriCal Engineering Award'},
      {section: 'CSE', winner: 'CSE-417: CADalysts', award: ''},
      {section: 'XYZ', winner: 'XYZ-1: Elsewhere'},
    ],
    ...overrides,
  };
}

/** CAP with winners on two of three tracks, CSE with one, CEE with none. */
export function winnerSections(): WinnerSection[] {
  return [
    {
      id: 'section-cap',
      code: 'CAP',
      label: 'Engineering Capstone',
      tracks: [
        {id: 'track-1', track_number: 1, topic: 'Mechanics', winner: 'CAP-203: Power Aspire'},
        {id: 'track-2', track_number: 2, topic: 'Health', winner: ''},
        {id: 'track-3', track_number: 3, topic: 'Farming', winner: 'CAP-208: Boll Busters'},
      ],
    },
    {
      id: 'section-cse',
      code: 'CSE',
      label: 'Software Engineering',
      tracks: [{id: 'track-5', track_number: 5, topic: 'Tools', winner: 'CSE-420: No Edge Left Behind'}],
    },
    {id: 'section-cee', code: 'CEE', label: 'Civil & Environmental', tracks: [
      {id: 'track-7', track_number: 7, topic: 'Water', winner: ''},
    ]},
  ];
}

export const display = (raw: unknown = {}): WinnersDisplay => resolveWinnersDisplay(raw);
