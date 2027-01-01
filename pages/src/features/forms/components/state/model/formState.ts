import type {
  ContactAnswer,
  FormDraft,
  FullNameAnswer,
  OwnResponse,
  SubmitResult,
  VerifiedValueAnswer,
} from '@/features/forms/api';

/**
 * What one question holds while the visitor edits it: text-like and number inputs keep their raw string,
 * choices their option ids, yes/no and consent a boolean, scales a number, full names their three parts,
 * account contacts `{contact_id}`, verified contacts `{value, ...proof}`, and uploads their upload ids.
 */
export type FieldValue =
  | string
  | string[]
  | boolean
  | number
  | null
  | FullNameAnswer
  | ContactAnswer
  | (VerifiedValueAnswer & {verifiedValue?: string});

export type FormAnswers = Record<string, FieldValue>;

export type FormNoticeKind =
  | 'stale'
  | 'restored'
  | 'draft_restored'
  | 'draft_saved'
  | 'draft_discarded'
  | 'editing';

export type FocusTarget = 'summary' | 'page' | 'result' | 'notice' | 'error';

/** DOM id of a focus target inside one instance (ids are unique per instance prefix). */
export const focusTargetId = (prefix: string, target: FocusTarget): string => `${prefix}-focus-${target}`;

export interface FormState {
  answers: FormAnswers;
  page: number;
  /** Pages whose client-side errors are shown (after Next or Submit was tried on them). */
  attemptedPages: number[];
  serverErrors: Record<string, string[]>;
  /** True after a failed Next/Submit, until the visitor moves on: shows the error summary. */
  showSummary: boolean;
  phase: 'editing' | 'submitting' | 'submitted';
  submitError: string | null;
  /** The server needs a signed-in member (the session ended while the form was open). */
  signInRequired: boolean;
  result: SubmitResult | null;
  /** Idempotency key of this submission attempt: reused by every retry until one succeeds. */
  submissionKey: string;
  editingResponseId: string | null;
  attachedFiles?: OwnResponse['files'];
  draftFiles?: FormDraft['files'];
  notice: FormNoticeKind | null;
  /** Questions whose files or verification must be added again after an update or draft restore. */
  clearedQuestions: string[];
  focus: {target: FocusTarget; seq: number} | null;
}

export type FormAction =
  | {type: 'change'; id: string; value: FieldValue}
  | {type: 'go_to_page'; page: number}
  | {type: 'invalid'; page: number; pages: number[]}
  | {type: 'submit_start'}
  | {type: 'submit_success'; result: SubmitResult}
  | {
      type: 'submit_failure';
      message: string | null;
      fieldErrors?: Record<string, string[]>;
      page?: number;
      signInRequired?: boolean;
    }
  | {
      type: 'load_answers';
      answers: FormAnswers;
      notice: FormNoticeKind | null;
      editingResponseId?: string | null;
      attachedFiles?: OwnResponse['files'];
      clearedQuestions?: string[];
    }
  | {type: 'notice'; notice: FormNoticeKind | null; clearedQuestions?: string[]}
  | {type: 'reset'; answers: FormAnswers; submissionKey: string};

export function createFormState(answers: FormAnswers, submissionKey: string, notice: FormNoticeKind | null): FormState {
  return {
    answers,
    page: 0,
    attemptedPages: [],
    serverErrors: {},
    showSummary: false,
    phase: 'editing',
    submitError: null,
    signInRequired: false,
    result: null,
    submissionKey,
    editingResponseId: null,
    notice,
    clearedQuestions: [],
    focus: null,
  };
}

const focusOn = (state: FormState, target: FocusTarget): FormState['focus'] => ({
  target,
  seq: (state.focus?.seq ?? 0) + 1,
});

function withoutKey(errors: Record<string, string[]>, id: string): Record<string, string[]> {
  if (!(id in errors)) return errors;
  const next = {...errors};
  delete next[id];
  return next;
}

function failure(state: FormState, action: Extract<FormAction, {type: 'submit_failure'}>): FormState {
  const fieldErrors = action.fieldErrors ?? {};
  const hasFieldErrors = Object.keys(fieldErrors).length > 0;
  return {
    ...state,
    phase: 'editing',
    submitError: action.message,
    serverErrors: fieldErrors,
    signInRequired: Boolean(action.signInRequired),
    page: action.page ?? state.page,
    showSummary: hasFieldErrors,
    focus: focusOn(state, hasFieldErrors ? 'summary' : 'error'),
  };
}

export function formReducer(state: FormState, action: FormAction): FormState {
  switch (action.type) {
    case 'change':
      return {
        ...state,
        answers: {...state.answers, [action.id]: action.value},
        serverErrors: withoutKey(state.serverErrors, action.id),
      };
    case 'go_to_page':
      return {...state, page: action.page, showSummary: false, focus: focusOn(state, 'page')};
    case 'invalid':
      return {
        ...state,
        page: action.page,
        attemptedPages: Array.from(new Set([...state.attemptedPages, ...action.pages])),
        showSummary: true,
        submitError: null,
        focus: focusOn(state, 'summary'),
      };
    case 'submit_start':
      return {...state, phase: 'submitting', submitError: null, showSummary: false};
    case 'submit_success':
      return {...state, phase: 'submitted', result: action.result, notice: null, focus: focusOn(state, 'result')};
    case 'submit_failure':
      return failure(state, action);
    case 'load_answers':
      return {
        ...createFormState(action.answers, state.submissionKey, action.notice),
        editingResponseId: action.editingResponseId ?? null,
        attachedFiles: action.attachedFiles,
        clearedQuestions: action.clearedQuestions ?? [],
        focus: action.notice ? focusOn(state, 'notice') : null,
      };
    case 'notice':
      return {
        ...state, notice: action.notice, clearedQuestions: action.clearedQuestions ?? [],
        focus: action.notice ? focusOn(state, 'notice') : state.focus,
      };
    case 'reset':
      return {...createFormState(action.answers, action.submissionKey, null), focus: focusOn(state, 'page')};
  }
}
