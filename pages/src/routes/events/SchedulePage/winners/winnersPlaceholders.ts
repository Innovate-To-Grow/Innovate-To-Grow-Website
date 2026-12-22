import {WINNERS_CUSTOM_HTML_POSITIONS, type WinnersDisplay} from '@/features/events/api';
import {awardLabel, customHtmlAt, winningSections, type WinnerSection, type WinnersData} from './winnersModel';

/**
 * Synced info in custom HTML blocks: words in double curly brackets that the winners section replaces with the event's
 * own data each time it renders, on the public site and in the admin's preview alike (WinnersSection passes the values
 * to WinnersCustomHtml):
 *
 *   {{event_name}}, {{heading}}                       the event's name; the section's heading
 *   {{winner N}}, {{winner N name}}, {{award N}}      grand award N, in the order the section lists them: its winning
 *                                                     team, that team without its team number, and its label
 *   {{track winner N}}, {{track N}}, {{track N topic}} track winner N, class by class as the section lists them: the
 *                                                     winning team, its card's title ("Track 3") and its topic
 *
 * Reading is forgiving: capitals, spaces, underscores, hyphens and leading zeros don't matter ({{Winner 1}},
 * {{winner_1}} and {{winner01}} are {{winner1}}). A word that matches nothing (a typo, or {{winner 9}} with two grand
 * awards) becomes nothing, and the admin preview lists it (unmatchedPlaceholders). The values come from the winners
 * whatever the settings show, so a block can present winners in its own way while a part is hidden.
 *
 * Safety and order: the backend sanitized the block before sending it; each value goes in HTML-escaped, so it is text
 * even inside an attribute; then SafeHtml sanitizes the result again. A value can never add markup or skip a sanitizer.
 * The admin page's Insert buttons and table list the same words and values (src/apps/event/services/schedule_display/
 * placeholders.py); a test on each side pins the same example.
 */

/** A word between double curly brackets. No brackets, angle brackets or quotes inside, so it never spans markup. */
const PLACEHOLDER = /\{\{([^{}<>"']{1,60})\}\}/g;

/** "CAP-202: Once Upon a Spine": one word first (the team number when it holds a digit), a colon, then the name. */
const TEAM_PREFIX = /^\s*([^\s:]+)\s*:([\s\S]*)$/;

const ESCAPES: Record<string, string> = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};

/** Plain text made safe anywhere in HTML: between tags or inside a quoted attribute. */
export const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ESCAPES[char]);

/** How a word is looked up: lower case, without spaces, underscores, hyphens or leading zeros ("winner1name"). */
export const placeholderKey = (word: string) =>
  word
    .toLowerCase()
    .replace(/[\s_-]+/g, '')
    .replace(/[0-9]+/g, (digits) => String(Number(digits)));

/** A winner without its team number ("Once Upon a Spine"), or the whole winner when it does not start with one. */
export function projectName(winner: string): string {
  const match = TEAM_PREFIX.exec(winner);
  const name = match ? match[2].trim() : '';
  return match && /[0-9]/.test(match[1]) && name ? name : winner;
}

/** Each word's value in one winners section, by its lookup key (placeholderKey). */
export type PlaceholderValues = ReadonlyMap<string, string>;

/** The values of the words in this section: the event's, each grand award's and each track winner's. */
export function placeholderValues(
  data: WinnersData,
  sections: WinnerSection[],
  display: WinnersDisplay,
): PlaceholderValues {
  const values = new Map([
    ['eventname', data.event.name],
    ['heading', display.heading],
  ]);
  (data.grand_winners ?? []).forEach((grandWinner, index) => {
    values.set(`winner${index + 1}`, grandWinner.winner);
    values.set(`winner${index + 1}name`, projectName(grandWinner.winner));
    values.set(`award${index + 1}`, awardLabel(grandWinner, display));
  });
  winningSections(sections)
    .flatMap((section) => section.tracks)
    .forEach((track, index) => {
      values.set(`trackwinner${index + 1}`, track.winner);
      values.set(`track${index + 1}`, `Track ${track.track_number}`);
      values.set(`track${index + 1}topic`, track.topic);
    });
  return values;
}

export interface FilledHtml {
  html: string;
  /** The words that matched nothing, as typed and in the order they appear (a word used twice is listed twice). */
  unmatched: string[];
}

/** `html` with each word replaced by its value, HTML-escaped; a word that matches nothing is left out. */
export function fillPlaceholders(html: string, values: PlaceholderValues): FilledHtml {
  const unmatched: string[] = [];
  const filled = html.replace(PLACEHOLDER, (word: string, inner: string) => {
    const value = values.get(placeholderKey(inner));
    if (value !== undefined) return escapeHtml(String(value));
    unmatched.push(word);
    return '';
  });
  return {html: filled, unmatched};
}

/** The words that match nothing in the blocks the section shows, each once, in the order they appear on the page. */
export function unmatchedPlaceholders(display: WinnersDisplay, values: PlaceholderValues): string[] {
  const blocks = WINNERS_CUSTOM_HTML_POSITIONS.flatMap((position) => customHtmlAt(display, position));
  return [...new Set(blocks.flatMap((block) => fillPlaceholders(block.html, values).unmatched))];
}
