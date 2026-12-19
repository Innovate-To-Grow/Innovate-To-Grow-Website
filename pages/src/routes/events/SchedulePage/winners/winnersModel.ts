import type {CSSProperties} from 'react';
import {
  WINNERS_TEXT_SIZE_TARGETS,
  type EventSchedulePayload,
  type ScheduleSection,
  type ScheduleTrack,
  type WinnersCustomHtmlPosition,
  type WinnersDisplay,
  type WinnersTextSize,
  type WinnersTextSizes,
} from '@/features/events/api';

export type GrandWinner = EventSchedulePayload['grand_winners'][number];

/** What the winners section needs of a track; the public schedule's tracks and the admin preview's both have it. */
export type WinnerTrack = Pick<ScheduleTrack, 'id' | 'track_number' | 'topic' | 'winner'>;

export interface WinnerSection extends Pick<ScheduleSection, 'id' | 'code' | 'label'> {
  tracks: WinnerTrack[];
}

/** The event and its grand winners: from the public schedule payload, or from the admin preview's winners payload. */
export interface WinnersData {
  event: {id: string; name: string};
  show_winners: boolean;
  grand_winners: GrandWinner[];
}

// Sponsor-neutral on purpose: the sponsor changes from event to event, and its name comes from the sheet. Mirrored by
// NEUTRAL_AWARD_LABELS in src/apps/event/services/schedule_display/defaults.py (the admin's label hints).
const GRAND_AWARD_LABELS: Record<string, string> = {
  CAP: 'Engineering Award',
  CSE: 'Software Award',
  CEE: 'Civil & Environmental Award',
  ENGSL: 'Engineering Award',
};

export const grandAwardLabel = (sectionCode: string) => GRAND_AWARD_LABELS[sectionCode] ?? 'Grand Award';

/**
 * A grand award's label: the one typed for its class on the schedule's Winners display page, else the award's name
 * from the sheet's `Award:` row, else the class's neutral default.
 */
export function awardLabel(grandWinner: GrandWinner, display: WinnersDisplay): string {
  const typed = display.award_labels[grandWinner.section.toUpperCase()]?.trim();
  return typed || grandWinner.award?.trim() || grandAwardLabel(grandWinner.section);
}

/** Each class that has a track winner, with only its winning tracks, in the payload's order. */
export function winningSections(sections: WinnerSection[]): WinnerSection[] {
  return sections
    .map(({id, code, label, tracks}) => ({id, code, label, tracks: tracks.filter((track) => track.winner)}))
    .filter((section) => section.tracks.length > 0);
}

/** The custom HTML blocks to show at `position`, in list order: switched on and not blank. */
export const customHtmlAt = (display: WinnersDisplay, position: WinnersCustomHtmlPosition) =>
  display.custom_html.filter((block) => block.enabled && block.position === position && block.html.trim() !== '');

/**
 * What each text size multiplies its part's text by, on top of the size the grand-award style gives it: Small is
 * 87.5%, Large 125% and Extra large 150%. scheduleWinnersSizes.css applies the factor; "default" (1) needs no rule.
 */
export const TEXT_SIZE_SCALE: Readonly<Record<WinnersTextSize, number>> = Object.freeze({
  small: 0.875,
  default: 1,
  large: 1.25,
  extra_large: 1.5,
});

/** A part's data-<part>-size hook on the section: its size, or none for "default", so the markup stays as it was. */
export const textSizeHook = (size: WinnersTextSize) => (size === 'default' ? undefined : size);

const scaleOf = (size: WinnersTextSize) => (size === 'default' ? undefined : TEXT_SIZE_SCALE[size]);

/**
 * The factor of each part whose size is not "default", as the custom property scheduleWinnersSizes.css reads (a part
 * left at "default" gets none); no style at all while every part is "default".
 */
export function textSizeScales(sizes: WinnersTextSizes): CSSProperties | undefined {
  if (WINNERS_TEXT_SIZE_TARGETS.every((target) => sizes[target] === 'default')) return undefined;
  return {
    '--winners-heading-scale': scaleOf(sizes.heading),
    '--winners-grand-label-scale': scaleOf(sizes.grand_label),
    '--winners-grand-winner-scale': scaleOf(sizes.grand_winner),
    '--winners-track-scale': scaleOf(sizes.track),
  } as CSSProperties;
}

/**
 * Whether a part the settings switch on has winners: the grand awards, or the track winners. Custom HTML never
 * counts: it shows only inside a section that has winners to show. Mirrored by has_winners_to_show in
 * src/apps/event/services/schedule_display/normalize.py, which keeps the custom HTML out of the API until then.
 */
export function hasWinnersToShow(data: WinnersData, sections: WinnerSection[], display: WinnersDisplay): boolean {
  const grand = display.grand.show && (data.grand_winners ?? []).length > 0;
  const tracks = display.tracks.show && sections.some((section) => section.tracks.some((track) => track.winner));
  return grand || tracks;
}

/** Whether visitors see the winners section at all: Show winners is on, and a part switched on has winners. */
export const showsWinnersSection = (data: WinnersData, sections: WinnerSection[], display: WinnersDisplay) =>
  data.show_winners && hasWinnersToShow(data, sections, display);

/**
 * Why visitors would not see the section the admin preview shows (none when they would). The same wording as the
 * notes on the admin page (src/apps/event/services/schedule_display/preview.py).
 */
export function hiddenSectionReasons(data: WinnersData, sections: WinnerSection[], display: WinnersDisplay): string[] {
  const reasons: string[] = [];
  if (!data.show_winners) reasons.push('Show winners is off: visitors see no winners section.');
  const anyWinners =
    (data.grand_winners ?? []).length > 0 || sections.some((section) => section.tracks.some((track) => track.winner));
  if (!anyWinners) reasons.push('No winners synced yet: add them to the sheet, then pull it.');
  else if (!hasWinnersToShow(data, sections, display)) {
    reasons.push('With these settings the section has no winners to show.');
  }
  return reasons;
}
