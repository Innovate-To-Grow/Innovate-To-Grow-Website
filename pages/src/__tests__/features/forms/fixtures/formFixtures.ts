import type {
  FormDefinition,
  FormLayoutItem,
  FormMemberContext,
  FormQuestionItem,
  SubmitResult,
} from '@/features/forms/api';

/** A user_input question with every field present (override what the test needs). */
export const question = (
  id: string,
  type: FormQuestionItem['type'],
  overrides: Partial<FormQuestionItem> = {},
): FormQuestionItem => ({
  id,
  type,
  label: `Question ${id}`,
  help_text: '',
  placeholder: '',
  required: false,
  default: null,
  error_message: '',
  config: {},
  source: 'user_input',
  account: {profile_field: null, allow_inline_edit: false},
  verification: {mode: 'none', accept_account_verified: true},
  ...overrides,
});

/** A member_profile question reading `field` from the account. */
export const profileQuestion = (
  id: string,
  type: FormQuestionItem['type'],
  field: NonNullable<FormQuestionItem['account']['profile_field']>,
  overrides: Partial<FormQuestionItem> = {},
): FormQuestionItem =>
  question(id, type, {source: 'member_profile', account: {profile_field: field, allow_inline_edit: false}, ...overrides});

export const layout = (id: string, type: FormLayoutItem['type'], overrides: Partial<FormLayoutItem> = {}): FormLayoutItem => ({
  id,
  type,
  ...overrides,
});

export const options = (...labels: string[]) => labels.map((label, index) => ({id: `o${index + 1}`, label}));

export const definition = (overrides: Partial<FormDefinition> = {}): FormDefinition => ({
  id: 'form-1',
  slug: 'feedback',
  title: 'Feedback form',
  description: 'Tell us what you think.',
  status: 'open',
  status_reason: '',
  opens_at: null,
  closes_at: null,
  closed_message: '',
  access: {mode: 'public', requires_login: false, allowed_email_domains: []},
  version: {id: 'v1', number: 1},
  items: [question('q1', 'short_text', {label: 'Your name', required: true})],
  settings: {
    confirmation_type: 'message',
    allow_save_resume: false,
    allow_response_editing: false,
    edit_window_hours: 0,
    max_total_upload_mb: 10,
    submission_limit_mode: 'multiple',
    submission_limit_field_id: null,
  },
  standalone_url: '/forms/feedback',
  ...overrides,
});

export const memberDefinition = (overrides: Partial<FormDefinition> = {}): FormDefinition =>
  definition({access: {mode: 'login_required', requires_login: true, allowed_email_domains: []}, ...overrides});

export const memberContext = (overrides: Partial<FormMemberContext> = {}): FormMemberContext => ({
  eligibility: {eligible: true, code: 'eligible', detail: ''},
  existing_response: null,
  draft: null,
  profile: {first_name: 'Ada', middle_name: '', last_name: 'Lovelace', organization: 'UC Merced', job_title: 'Engineer'},
  emails: [
    {id: 'e1', address: 'ada@ucmerced.edu', type: 'primary', is_primary: true, verified: true},
    {id: 'e2', address: 'ada@example.com', type: 'secondary', is_primary: false, verified: false},
  ],
  phones: [{id: 'p1', e164: '+12095550100', display: '(209) 555-0100', verified: true, is_default: true}],
  trusted_channels: [],
  ...overrides,
});

export const submitResult = (overrides: Partial<SubmitResult> = {}): SubmitResult => ({
  id: 'resp-1',
  number: 1,
  submitted_at: '2026-12-01T18:00:00Z',
  confirmation: {type: 'message', message: 'Thanks for your feedback!', redirect_url: ''},
  editable_until: null,
  ...overrides,
});

/** An axios-like rejection with a response. */
export const apiError = (status: number, data: Record<string, unknown> = {}) =>
  Object.assign(new Error(`Request failed with status ${status}`), {isAxiosError: true, response: {status, data, headers: {}}});

/** An axios-like network failure (no response). */
export const networkError = () => Object.assign(new Error('Network Error'), {isAxiosError: true});

export const guest = {isAuthenticated: false, isInitializing: false, user: null};
export const initializing = {isAuthenticated: false, isInitializing: true, user: null};
export const signedIn = (memberUuid = 'member-1') => ({
  isAuthenticated: true,
  isInitializing: false,
  user: {member_uuid: memberUuid, email: `${memberUuid}@ucmerced.edu`},
});
