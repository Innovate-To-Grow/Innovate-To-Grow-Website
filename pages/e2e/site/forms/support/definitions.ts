// Dynamic form definitions, member contexts and CMS pages for the mocked respondent specs. Typed with the
// app's own API types (tsconfig.e2e.json), so a contract change breaks these builders at compile time.
import type {CMSBlock, CMSPageResponse} from '../../../../src/features/cms/api';
import type {
  FormDefinition,
  FormLayoutItem,
  FormMemberContext,
  FormQuestionItem,
  SubmitResult,
} from '../../../../src/features/forms/api';
import {cmsPageResponse} from '../../../helpers';

/** A user_input question with every key present; override what the spec needs. */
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

/** A member_profile question that reads `field` from the signed-in member's account. */
export const profileQuestion = (
  id: string,
  type: FormQuestionItem['type'],
  field: NonNullable<FormQuestionItem['account']['profile_field']>,
  overrides: Partial<FormQuestionItem> = {},
): FormQuestionItem =>
  question(id, type, {source: 'member_profile', account: {profile_field: field, allow_inline_edit: false}, ...overrides});

/** A typed email/phone that must be verified with a form-scoped code. */
export const verifiedQuestion = (id: string, type: 'email' | 'phone', overrides: Partial<FormQuestionItem> = {}) =>
  question(id, type, {verification: {mode: 'required', accept_account_verified: false}, ...overrides});

export const layout = (id: string, type: FormLayoutItem['type'], overrides: Partial<FormLayoutItem> = {}): FormLayoutItem => ({
  id,
  type,
  ...overrides,
});

export const choices = (...labels: string[]) => labels.map((label, index) => ({id: `o${index + 1}`, label}));

export const formDefinition = (overrides: Partial<FormDefinition> = {}): FormDefinition => {
  const slug = overrides.slug ?? 'feedback';
  return {
    id: `form-${slug}`,
    slug,
    title: 'Feedback form',
    description: 'Tell us what you think.',
    status: 'open',
    status_reason: '',
    opens_at: null,
    closes_at: null,
    closed_message: '',
    access: {mode: 'public', requires_login: false, allowed_email_domains: []},
    version: {id: `version-${slug}-1`, number: 1},
    items: [question('name', 'short_text', {label: 'Your name', required: true})],
    settings: {
      confirmation_type: 'message',
      allow_save_resume: false,
      allow_response_editing: false,
      edit_window_hours: 0,
      max_total_upload_mb: 10,
      submission_limit_mode: 'multiple',
      submission_limit_field_id: null,
    },
    standalone_url: `/forms/${slug}`,
    ...overrides,
  };
};

export const LOGIN_REQUIRED = {mode: 'login_required', requires_login: true, allowed_email_domains: []} as const;

/** Three pages: who you are, a choice, and feedback (with section titles and page breaks). */
export const multiPageDefinition = (overrides: Partial<FormDefinition> = {}) =>
  formDefinition({
    slug: 'workshop',
    title: 'Workshop sign-up',
    description: 'Reserve a seat at the spring workshop.',
    items: [
      question('name', 'short_text', {label: 'Full name', required: true}),
      question('email', 'email', {label: 'Email address', required: true}),
      layout('break-1', 'page_break'),
      question('track', 'single_choice', {label: 'Track', required: true, config: {options: choices('Design', 'Data')}}),
      layout('break-2', 'page_break'),
      question('comments', 'paragraph', {label: 'Comments'}),
      question('agree', 'consent', {label: 'Consent', required: true, config: {statement: 'I agree to the workshop rules.'}}),
    ],
    ...overrides,
  });

export const memberContext = (overrides: Partial<FormMemberContext> = {}): FormMemberContext => ({
  eligibility: {eligible: true, code: 'eligible', detail: ''},
  existing_response: null,
  draft: null,
  profile: {first_name: 'Ada', middle_name: '', last_name: 'Lovelace', organization: 'UC Merced', job_title: 'Engineer'},
  emails: [
    {id: 'email-primary', address: 'ada@ucmerced.edu', type: 'primary', is_primary: true, verified: true},
    {id: 'email-personal', address: 'ada@example.com', type: 'secondary', is_primary: false, verified: false},
    {id: 'email-work', address: 'ada@work.example.com', type: 'other', is_primary: false, verified: true},
  ],
  phones: [
    {id: 'phone-main', e164: '+12095550100', display: '(209) 555-0100', verified: true, is_default: true},
    {id: 'phone-spare', e164: '+12095550111', display: '(209) 555-0111', verified: false, is_default: false},
  ],
  trusted_channels: [
    {kind: 'email', contact_id: 'email-primary', masked: 'a•••@ucmerced.edu'},
    {kind: 'phone', contact_id: 'phone-main', masked: '(•••) •••-0100'},
  ],
  ...overrides,
});

export const submitResult = (overrides: Partial<SubmitResult> = {}): SubmitResult => ({
  id: 'response-e2e-1',
  number: 1,
  submitted_at: '2026-12-01T18:00:00Z',
  confirmation: {type: 'message', message: 'Thanks! Your seat is reserved.', redirect_url: ''},
  editable_until: null,
  ...overrides,
});

/** A `dynamic_form` CMS block at `sortOrder`. */
export const formBlock = (slug: string, sortOrder: number, data: Record<string, unknown> = {}): CMSBlock => ({
  block_type: 'dynamic_form',
  sort_order: sortOrder,
  data: {form_slug: slug, show_title: true, show_description: true, width: 'standard', show_progress: true, ...data},
});

/** A CMS page at `/<slug>` holding the given blocks. */
export const formPage = (slug: string, blocks: CMSBlock[]): CMSPageResponse =>
  cmsPageResponse({slug, route: `/${slug}`, title: 'Forms', blocks});

/** The root section of one form instance (its id is `dynamic-form-<slug>-<sort order>`). */
export const instanceSelector = (slug: string, sortOrder: number) => `#dynamic-form-${slug}-${sortOrder}`;
