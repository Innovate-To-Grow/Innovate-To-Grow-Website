/**
 * How a schedule's winners section looks: `winners_display` in GET /api/event/schedule/, set on the schedule's
 * Winners display page in the admin. The backend always sends the complete, normalized object; the fallback here only
 * covers an older backend that sends none (or no `sizes`), and it is today's look. Keep WINNERS_DISPLAY_DEFAULTS in
 * step with the backend's (src/apps/event/services/schedule_display/defaults.py): a test on each side pins them.
 */

export type GrandAwardStyle = 'line' | 'large' | 'card';

/** line: today's one line per award; large: bigger text over a rule in the class colour; card: one card per award. */
export const GRAND_AWARD_STYLES: readonly GrandAwardStyle[] = ['line', 'large', 'card'];

/** Where a custom HTML block goes in the winners section. */
export type WinnersCustomHtmlPosition =
  | 'before_heading'
  | 'after_heading'
  | 'after_grand_awards'
  | 'between_grand_and_tracks'
  | 'after_track_winners'
  | 'end_of_section';

/**
 * The points in the order they render. A point beside a hidden part (the grand awards, say) stays where it is, so
 * blocks keep their order among themselves and around the parts that are shown.
 */
export const WINNERS_CUSTOM_HTML_POSITIONS: readonly WinnersCustomHtmlPosition[] = [
  'before_heading',
  'after_heading',
  'after_grand_awards',
  'between_grand_and_tracks',
  'after_track_winners',
  'end_of_section',
];

/** The most blocks a section takes (the backend's CUSTOM_HTML_MAX_BLOCKS): the rest of a longer list is dropped. */
export const WINNERS_CUSTOM_HTML_MAX_BLOCKS = 10;

/**
 * An admin's own HTML in the winners section. The backend sends only the switched-on blocks, sanitized and not blank,
 * and none while Show winners is off; the section renders `html` through SafeHtml (DOMPurify) all the same.
 */
export interface WinnersCustomHtmlBlock {
  id: string;
  position: WinnersCustomHtmlPosition;
  html: string;
  enabled: boolean;
}

/**
 * A part's text size. Each scales the size the grand-award style gives that text (the factors: TEXT_SIZE_SCALE in
 * routes/events/SchedulePage/winners/winnersModel.ts); "default" leaves it as the style draws it.
 */
export type WinnersTextSize = 'small' | 'default' | 'large' | 'extra_large';

export const WINNERS_TEXT_SIZES: readonly WinnersTextSize[] = ['small', 'default', 'large', 'extra_large'];

/** The parts with a text size: the heading, the grand awards' labels and winners, and the track winners. */
export type WinnersTextSizeTarget = 'heading' | 'grand_label' | 'grand_winner' | 'track';

export const WINNERS_TEXT_SIZE_TARGETS: readonly WinnersTextSizeTarget[] = [
  'heading',
  'grand_label',
  'grand_winner',
  'track',
];

export type WinnersTextSizes = Record<WinnersTextSizeTarget, WinnersTextSize>;

export interface WinnersDisplay {
  version: number;
  /** The heading's emphasised part; blank on the admin page means "Winners!". */
  heading: string;
  /** Whether the event's name follows the heading ("Winners! 2026 Fall I2G Event"). */
  show_event_name: boolean;
  grand: {show: boolean; style: GrandAwardStyle};
  /** A label typed for a class's grand award (by class code); it beats the sheet's `Award:` row and the default. */
  award_labels: Record<string, string>;
  tracks: {show: boolean};
  /** Custom HTML blocks in list order, which is their order at a shared position. */
  custom_html: WinnersCustomHtmlBlock[];
  /** A text size per part; "default" everywhere is the original look. */
  sizes: WinnersTextSizes;
}

export const WINNERS_DISPLAY_DEFAULTS: Readonly<WinnersDisplay> = Object.freeze({
  version: 1,
  heading: 'Winners!',
  show_event_name: true,
  grand: Object.freeze({show: true, style: 'line' as GrandAwardStyle}),
  award_labels: Object.freeze({}) as Record<string, string>,
  tracks: Object.freeze({show: true}),
  custom_html: Object.freeze([]) as unknown as WinnersCustomHtmlBlock[],
  sizes: Object.freeze<WinnersTextSizes>({
    heading: 'default',
    grand_label: 'default',
    grand_winner: 'default',
    track: 'default',
  }),
});

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const flag = (value: unknown, fallback: boolean): boolean => (typeof value === 'boolean' ? value : fallback);

const isGrandAwardStyle = (value: unknown): value is GrandAwardStyle =>
  typeof value === 'string' && (GRAND_AWARD_STYLES as readonly string[]).includes(value);

function awardLabels(value: unknown): Record<string, string> {
  if (!isRecord(value)) return {};
  const labels: Record<string, string> = {};
  for (const [code, label] of Object.entries(value)) {
    const text = typeof label === 'string' ? label.trim() : '';
    if (code.trim() && text) labels[code.trim().toUpperCase()] = text;
  }
  return labels;
}

const isCustomHtmlPosition = (value: unknown): value is WinnersCustomHtmlPosition =>
  typeof value === 'string' && (WINNERS_CUSTOM_HTML_POSITIONS as readonly string[]).includes(value);

/**
 * The valid blocks, the first ten: an object with a known position and text HTML. A block is on when `enabled` is
 * missing or true and off for any other value, as in the backend, so a switched-off block never shows by mistake.
 */
function customHtml(value: unknown): WinnersCustomHtmlBlock[] {
  if (!Array.isArray(value)) return [];
  const blocks: WinnersCustomHtmlBlock[] = [];
  for (const item of value) {
    if (blocks.length === WINNERS_CUSTOM_HTML_MAX_BLOCKS) break;
    if (!isRecord(item) || !isCustomHtmlPosition(item.position) || typeof item.html !== 'string') continue;
    const id = typeof item.id === 'string' && item.id ? item.id : `block-${blocks.length + 1}`;
    blocks.push({id, position: item.position, html: item.html, enabled: (item.enabled ?? true) === true});
  }
  return blocks;
}

const isTextSize = (value: unknown): value is WinnersTextSize =>
  typeof value === 'string' && (WINNERS_TEXT_SIZES as readonly string[]).includes(value);

const textSize = (value: unknown): WinnersTextSize => (isTextSize(value) ? value : 'default');

/** Each part's size: a known size as sent, else "default", as in the backend. */
function textSizes(value: unknown): WinnersTextSizes {
  const source = isRecord(value) ? value : {};
  return {
    heading: textSize(source.heading),
    grand_label: textSize(source.grand_label),
    grand_winner: textSize(source.grand_winner),
    track: textSize(source.track),
  };
}

/** The settings to render: each valid value of `raw`, and today's look for anything missing, unknown or invalid. */
export function resolveWinnersDisplay(raw: unknown): WinnersDisplay {
  const source = isRecord(raw) ? raw : {};
  const grand = isRecord(source.grand) ? source.grand : {};
  const tracks = isRecord(source.tracks) ? source.tracks : {};
  const heading = typeof source.heading === 'string' ? source.heading.trim() : '';
  return {
    version: WINNERS_DISPLAY_DEFAULTS.version,
    heading: heading || WINNERS_DISPLAY_DEFAULTS.heading,
    show_event_name: flag(source.show_event_name, WINNERS_DISPLAY_DEFAULTS.show_event_name),
    grand: {
      show: flag(grand.show, WINNERS_DISPLAY_DEFAULTS.grand.show),
      style: isGrandAwardStyle(grand.style) ? grand.style : WINNERS_DISPLAY_DEFAULTS.grand.style,
    },
    award_labels: awardLabels(source.award_labels),
    tracks: {show: flag(tracks.show, WINNERS_DISPLAY_DEFAULTS.tracks.show)},
    custom_html: customHtml(source.custom_html),
    sizes: textSizes(source.sizes),
  };
}
