import type {GrandWinner, WinnerSection, WinnerTrack, WinnersData} from './winnersModel';

/**
 * The admin's Winners display page posts the schedule's winners and its unsaved settings to /_winners-preview
 * (src/apps/event/static/event/js/schedule_admin/winners_display_frame.js):
 *
 *   { type: 'schedule-winners-preview', nonce, seq, payload, context }
 *
 * The payload has the shape of the public schedule payload's winners part. It is read defensively: text becomes
 * strings, anything malformed is dropped, so a bad message can blank the preview but never break it.
 */
export const PREVIEW_MESSAGE_TYPE = 'schedule-winners-preview';

export interface WinnersPreviewPayload extends WinnersData {
  sections: Array<WinnerSection & {display_order: number}>;
  /** Resolved with resolveWinnersDisplay, like the public payload's. */
  winners_display: unknown;
}

export interface WinnersPreviewMessage {
  seq: number;
  payload: WinnersPreviewPayload;
}

type Raw = Record<string, unknown>;

const isRecord = (value: unknown): value is Raw => typeof value === 'object' && value !== null && !Array.isArray(value);
const text = (value: unknown): string => (typeof value === 'string' ? value : typeof value === 'number' ? String(value) : '');
const records = (value: unknown): Raw[] => (Array.isArray(value) ? value.filter(isRecord) : []);
const count = (value: unknown): number => (typeof value === 'number' && Number.isFinite(value) ? value : 0);

function grandWinner(raw: Raw): GrandWinner {
  return {section: text(raw.section), winner: text(raw.winner), award: text(raw.award)};
}

function track(raw: Raw): WinnerTrack {
  return {id: text(raw.id), track_number: count(raw.track_number), topic: text(raw.topic), winner: text(raw.winner)};
}

function section(raw: Raw): WinnersPreviewPayload['sections'][number] {
  return {
    id: text(raw.id),
    code: text(raw.code),
    label: text(raw.label),
    display_order: count(raw.display_order),
    tracks: records(raw.tracks).map(track),
  };
}

/** The message's sequence number and payload, or null when it is not a preview message carrying `nonce`. */
export function parseWinnersPreviewMessage(data: unknown, nonce: string): WinnersPreviewMessage | null {
  if (!nonce || !isRecord(data) || data.type !== PREVIEW_MESSAGE_TYPE || data.nonce !== nonce) return null;
  const seq = data.seq;
  if (typeof seq !== 'number' || !Number.isFinite(seq) || !isRecord(data.payload)) return null;
  const payload = data.payload;
  const event = isRecord(payload.event) ? payload.event : {};
  return {
    seq,
    payload: {
      event: {id: text(event.id), name: text(event.name)},
      show_winners: payload.show_winners === true,
      grand_winners: records(payload.grand_winners)
        .map(grandWinner)
        .filter((winner) => winner.section && winner.winner),
      sections: records(payload.sections).map(section),
      winners_display: payload.winners_display,
    },
  };
}
