// Answers, submissions, own responses and drafts of the dynamic_forms public API (section 5 of the contract).

import type {FormVersionRef} from './types';

export interface FullNameAnswer {
  first: string;
  middle: string;
  last: string;
}

/** A `member_profile` text/full-name answer: the value shown; the server re-reads the account. */
export interface ExpectedAnswer {
  expected: string | FullNameAnswer;
}

/** A form-scoped check. Email also needs a token. Never saved to drafts. */
interface VerificationProof {
  challenge_id?: string;
  verification_token?: string;
}

/** A `member_profile` contact. Some forms require a new code even for verified contacts. */
export interface ContactAnswer extends VerificationProof {
  contact_id: string | null;
}

/** A `user_input` email/phone answer that needs verification. */
export interface VerifiedValueAnswer extends VerificationProof {
  value: string;
}

export type FormAnswerPayload =
  | string | number | boolean | string[] | FullNameAnswer | ExpectedAnswer | ContactAnswer | VerifiedValueAnswer | null;

export type FormAnswersPayload = Record<string, FormAnswerPayload>;

export type FormSubmissionSource = {kind: 'page'; route: string; sort_order: number} | {kind: 'standalone'};

export interface SubmitPayload {
  version_id: string;
  submission_key: string;
  source: FormSubmissionSource;
  answers: FormAnswersPayload;
}

export interface UpdateResponsePayload {
  version_id: string;
  answers: FormAnswersPayload;
}

export interface SubmitResult {
  id: string;
  number: number;
  submitted_at: string;
  confirmation: {type: 'message' | 'redirect'; message: string; redirect_url: string};
  /** Availability after this write, including the last response slot. Absent on older servers. */
  form_open?: boolean;
  editable_until: string | null;
}

/** A current attachment in the member's own response, or a verified temporary file of their draft. */
export interface OwnResponseFile {
  upload_id: string;
  name: string;
  size: number;
  content_type: string;
}

/** `GET dynamic-forms/<slug>/responses/<id>/`: the member's own response, in the answer encoding. */
export interface OwnResponse {
  id: string;
  number: number;
  answers: FormAnswersPayload;
  /** Typed contacts already verified on this response. The server checks the value again on update. */
  verified_fields?: string[];
  /** Per answered file question (item id): its current files' metadata. Missing from older servers. */
  files?: Record<string, OwnResponseFile[]>;
  version: FormVersionRef;
  editable_until: string | null;
  form_open?: boolean;
  can_edit: boolean;
}

export interface FormDraft {
  answers: FormAnswersPayload;
  updated_at: string;
  version_id?: string;
  files?: Record<string, OwnResponseFile[]>;
  /** Labels of questions with uploads that could not be restored, including removed questions. */
  unavailable_file_fields?: string[];
}

export interface SaveDraftPayload {
  version_id: string;
  submission_key?: string;
  answers: FormAnswersPayload;
}

/** Error body of every dynamic_forms endpoint. */
export interface FormApiErrorBody {
  detail: string;
  code: string;
  field_errors?: Record<string, string[]>;
  version?: FormVersionRef;
  response_id?: string;
}
