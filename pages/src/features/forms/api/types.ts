// Mirrors the dynamic_forms public API (`/dynamic-forms/<slug>/...`): snake_case, UUIDs as strings,
// timestamps as ISO 8601 strings. Every string the API returns is plain text (never HTML).

import type {FormDraft} from './submissionTypes';

export type * from './submissionTypes';

export type FormStatus = 'open' | 'scheduled' | 'closed' | 'archived';
export type FormAccessMode = 'public' | 'login_required' | 'restricted';

export type FormTextType =
  | 'short_text' | 'paragraph' | 'full_name' | 'first_name' | 'middle_name' | 'last_name'
  | 'organization' | 'job_title' | 'email' | 'phone' | 'url';
export type FormChoiceType =
  | 'number' | 'single_choice' | 'checkboxes' | 'dropdown' | 'yes_no' | 'rating' | 'linear_scale';
export type FormTemporalType = 'date' | 'time' | 'datetime';
export type FormQuestionType = FormTextType | FormChoiceType | FormTemporalType | 'file_upload' | 'consent';
export type FormLayoutType = 'section' | 'page_break' | 'heading' | 'description' | 'divider';

/** The account fields a `member_profile` question may read. */
export type FormProfileField =
  | 'first_name' | 'middle_name' | 'last_name' | 'full_name' | 'organization' | 'job_title' | 'email' | 'phone';
export type FormProfileTextKey = 'first_name' | 'middle_name' | 'last_name' | 'organization' | 'job_title';

export interface FormChoiceOption {
  id: string;
  label: string;
}

/**
 * Type-specific settings. Only the keys of the question's type are present; the server sends every one of them,
 * with null for a setting that is not set (so read them with `typeof` / `??`, never `!== undefined`).
 */
export interface FormItemConfig {
  min_length?: number | null; max_length?: number | null;
  pattern?: 'letters' | 'digits' | 'alphanumeric' | 'no_spaces' | null;
  show_middle?: boolean | null; require_middle?: boolean | null;
  allowed_domains?: string[] | null;
  min?: number | null; max?: number | null; integer_only?: boolean | null; decimal_places?: number | null;
  options?: FormChoiceOption[] | null; min_selections?: number | null; max_selections?: number | null;
  min_label?: string | null; max_label?: string | null;
  min_date?: string | null; max_date?: string | null; min_time?: string | null; max_time?: string | null;
  min_datetime?: string | null; max_datetime?: string | null;
  allowed_types?: string[] | null; max_files?: number | null; max_file_size_mb?: number | null;
  statement?: string | null; link_url?: string | null; link_label?: string | null;
}

export interface FormQuestionItem {
  id: string;
  type: FormQuestionType;
  label: string;
  help_text: string;
  placeholder: string;
  required: boolean;
  default: string | number | boolean | string[] | null;
  error_message: string;
  config: FormItemConfig;
  source: 'user_input' | 'member_profile';
  account: {profile_field: FormProfileField | null; allow_inline_edit: boolean};
  verification: {mode: 'none' | 'required'; accept_account_verified: boolean};
}

export interface FormLayoutItem {
  id: string;
  type: FormLayoutType;
  label?: string;
  text?: string;
}

export type FormItem = FormQuestionItem | FormLayoutItem;

export interface FormVersionRef {
  id: string;
  number: number;
}

export type FormSubmissionLimitMode = 'multiple' | 'one_per_account' | 'one_per_email' | 'one_per_phone';

export interface FormPublicSettings {
  confirmation_type: 'message' | 'redirect';
  /** Only supplied by admin previews. Live forms receive the message after submission. */
  confirmation_message?: string;
  allow_save_resume: boolean;
  allow_response_editing: boolean;
  edit_window_hours: number;
  max_total_upload_mb: number;
  submission_limit_mode: FormSubmissionLimitMode;
  submission_limit_field_id: string | null;
}

/** `GET dynamic-forms/<slug>/`: the published definition (items only while the form is open). */
export interface FormDefinition {
  id: string;
  slug: string;
  title: string;
  description: string;
  status: FormStatus;
  status_reason: string;
  opens_at: string | null;
  closes_at: string | null;
  closed_message: string;
  access: {mode: FormAccessMode; requires_login: boolean; allowed_email_domains: string[]};
  version: FormVersionRef;
  items: FormItem[];
  settings: FormPublicSettings;
  standalone_url: string | null;
  /**
   * A first-party page that places the form live (a site path, possibly with an anchor), or null: where an embed
   * sends visitors when the form has no standalone page. Older servers omit it.
   */
  live_url?: string | null;
}

export interface FormExistingResponse {
  id: string;
  number: number;
  submitted_at: string;
  editable_until: string | null;
  can_edit: boolean;
}

export interface FormMemberEmail {
  id: string;
  address: string;
  type: 'primary' | 'secondary' | 'other';
  is_primary: boolean;
  verified: boolean;
}

export interface FormMemberPhone {
  id: string;
  e164: string;
  display: string;
  verified: boolean;
  is_default: boolean;
}

export interface FormTrustedChannel {
  kind: 'email' | 'phone';
  contact_id: string;
  masked: string;
}

/** `GET dynamic-forms/<slug>/me/` (signed-in members only). */
export interface FormMemberContext {
  eligibility: {eligible: boolean; code: string; detail: string};
  existing_response: FormExistingResponse | null;
  draft: FormDraft | null;
  profile: Partial<Record<FormProfileTextKey, string>>;
  emails?: FormMemberEmail[];
  phones?: FormMemberPhone[];
  trusted_channels: FormTrustedChannel[];
}
