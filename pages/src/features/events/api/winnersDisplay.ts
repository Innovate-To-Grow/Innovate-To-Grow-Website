/**
 * How a schedule's winners section looks: `winners_display` in GET /api/event/schedule/, set on the schedule's
 * Winners display page in the admin. The backend always sends the complete, normalized object; the fallback here only
 * covers an older backend that sends none, and it is today's look. Keep WINNERS_DISPLAY_DEFAULTS in step with the
 * backend's (src/apps/event/services/schedule_display/defaults.py): a test on each side pins them.
 */

export type GrandAwardStyle = 'line' | 'large' | 'card';

/** line: today's one line per award; large: bigger text over a rule in the class colour; card: one card per award. */
export const GRAND_AWARD_STYLES: readonly GrandAwardStyle[] = ['line', 'large', 'card'];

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
}

export const WINNERS_DISPLAY_DEFAULTS: Readonly<WinnersDisplay> = Object.freeze({
  version: 1,
  heading: 'Winners!',
  show_event_name: true,
  grand: Object.freeze({show: true, style: 'line' as GrandAwardStyle}),
  award_labels: Object.freeze({}) as Record<string, string>,
  tracks: Object.freeze({show: true}),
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
  };
}
