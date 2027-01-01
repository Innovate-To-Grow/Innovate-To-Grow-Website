import type {
  FormAccessMode,
  FormDefinition,
  FormItem,
  FormPublicSettings,
  FormStatus,
} from '@/features/forms/api';

const STATUSES: FormStatus[] = ['open', 'scheduled', 'closed', 'archived'];
const ACCESS_MODES: FormAccessMode[] = ['public', 'login_required', 'restricted'];
const LIMIT_MODES: FormPublicSettings['submission_limit_mode'][] = [
  'multiple',
  'one_per_account',
  'one_per_email',
  'one_per_phone',
];

type Loose = Record<string, unknown>;

const isRecord = (value: unknown): value is Loose => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const str = (value: unknown): string => (typeof value === 'string' ? value : '');
const strOrNull = (value: unknown): string | null => (typeof value === 'string' && value ? value : null);
const oneOf = <T extends string>(value: unknown, allowed: readonly T[], fallback: T): T =>
  allowed.includes(value as T) ? (value as T) : fallback;

function normalizeItem(raw: unknown): FormItem | null {
  if (!isRecord(raw) || typeof raw.id !== 'string' || typeof raw.type !== 'string') return null;
  return {
    ...raw,
    id: raw.id,
    type: raw.type,
    label: str(raw.label),
    help_text: str(raw.help_text),
    placeholder: str(raw.placeholder),
    text: str(raw.text),
    required: raw.required === true,
    error_message: str(raw.error_message),
    config: isRecord(raw.config) ? raw.config : {},
    source: raw.source === 'member_profile' ? 'member_profile' : 'user_input',
    account: isRecord(raw.account) ? raw.account : {profile_field: null, allow_inline_edit: true},
    verification: isRecord(raw.verification) ? raw.verification : {mode: 'none', accept_account_verified: true},
    default: raw.default ?? null,
  } as unknown as FormItem;
}

function normalizeSettings(raw: unknown): FormPublicSettings {
  const settings = isRecord(raw) ? raw : {};
  return {
    confirmation_type: settings.confirmation_type === 'redirect' ? 'redirect' : 'message',
    ...(typeof settings.confirmation_message === 'string' ? {confirmation_message: settings.confirmation_message} : {}),
    allow_save_resume: settings.allow_save_resume === true,
    allow_response_editing: settings.allow_response_editing === true,
    edit_window_hours: typeof settings.edit_window_hours === 'number' ? settings.edit_window_hours : 72,
    max_total_upload_mb: typeof settings.max_total_upload_mb === 'number' ? settings.max_total_upload_mb : 50,
    submission_limit_mode: oneOf(settings.submission_limit_mode, LIMIT_MODES, 'multiple'),
    submission_limit_field_id: strOrNull(settings.submission_limit_field_id),
  };
}

/**
 * A definition from the API or from an admin preview, with every field the renderer reads present and of
 * the right type; null when it is not a form definition at all.
 */
export function normalizeDefinition(raw: unknown): FormDefinition | null {
  if (!isRecord(raw)) return null;
  const access = isRecord(raw.access) ? raw.access : {};
  const version = isRecord(raw.version) ? raw.version : {};
  const mode = oneOf(access.mode, ACCESS_MODES, 'public');
  return {
    id: str(raw.id),
    slug: str(raw.slug),
    title: str(raw.title),
    description: str(raw.description),
    status: oneOf(raw.status, STATUSES, 'closed'),
    status_reason: str(raw.status_reason),
    opens_at: strOrNull(raw.opens_at),
    closes_at: strOrNull(raw.closes_at),
    closed_message: str(raw.closed_message),
    access: {
      mode,
      requires_login: access.requires_login === true || mode !== 'public',
      allowed_email_domains: Array.isArray(access.allowed_email_domains)
        ? access.allowed_email_domains.filter((domain): domain is string => typeof domain === 'string')
        : [],
    },
    version: {id: str(version.id), number: typeof version.number === 'number' ? version.number : 0},
    items: (Array.isArray(raw.items) ? raw.items : []).map(normalizeItem).filter((item): item is FormItem => item !== null),
    settings: normalizeSettings(raw.settings),
    standalone_url: strOrNull(raw.standalone_url),
    live_url: strOrNull(raw.live_url),
  };
}

const SITE_TIME_ZONE = 'America/Los_Angeles';

/** "Monday, January 5, 2027 at 9:00 AM PST": the site's time zone, which form schedules use. */
export function formatFormDateTime(iso: string | null): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('en-US', {
    dateStyle: 'full',
    timeStyle: 'short',
    timeZone: SITE_TIME_ZONE,
  }) + ` ${zoneName(date)}`;
}

function zoneName(date: Date): string {
  const part = new Intl.DateTimeFormat('en-US', {timeZone: SITE_TIME_ZONE, timeZoneName: 'short'})
    .formatToParts(date)
    .find((piece) => piece.type === 'timeZoneName');
  return part?.value ?? '';
}
