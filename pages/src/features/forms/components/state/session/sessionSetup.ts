import type {
  FormDefinition,
  FormDraft,
  FormMemberContext,
  FormSubmissionSource,
  SubmitResult,
} from '@/features/forms/api';
import {decodeAnswers, initialAnswers} from '../model/answers';
import {createFormState, type FormState} from '../model/formState';
import {questionsOf} from '../model/items';
import {readStash} from './stash';

/** Everything one form instance's session needs from the renderer around it. */
export interface SessionSetup {
  slug: string;
  definition: FormDefinition;
  /** The signed-in member's private context (synthetic in previews); null for guests. */
  member: FormMemberContext | null;
  preview: boolean;
  /** Where a submission says it came from; null in previews. */
  source: FormSubmissionSource | null;
  /** Identifies this placement of the form (stash key). */
  placementKey: string;
  /** Who is reading a stash now ('anonymous' or a member id); null while sign-in state is unknown. */
  stashPrincipal: string | null;
  /** Who is typing these answers (a stash written now belongs to them). */
  owner: string;
  reloadDefinition: () => Promise<FormDefinition | null>;
  reloadMember: () => void;
}

/** A fresh idempotency key; reused for every retry of one submission. */
export function newSubmissionKey(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

const FRESH = {keepProofs: false, keepFiles: false};

/** Never restore raw upload ids from an old version or a server that did not check the files. */
function resumeDraft(definition: FormDefinition, member: FormMemberContext, draft: FormDraft, key: string): FormState {
  const sameVersion = draft.version_id === definition.version.id;
  const answers = decodeAnswers(definition.items, draft.answers, member, {...FRESH, keepConsent: sameVersion});
  const missing = new Set(draft.unavailable_file_fields);
  const draftFiles = sameVersion ? draft.files : undefined;
  for (const item of questionsOf(definition.items)) {
    if (item.type !== 'file_upload') continue;
    const ids = draft.answers[item.id];
    if (!Array.isArray(ids)) continue;
    const available = new Set(draftFiles?.[item.id]?.map((file) => file.upload_id));
    const restored = ids.filter((id) => available.has(id));
    answers[item.id] = restored;
    if (restored.length !== ids.length) missing.add(item.label.trim() || 'Untitled question');
  }
  return {...createFormState(answers, key, 'draft_restored'), draftFiles, clearedQuestions: [...missing]};
}

/** A session starts from stashed answers (after a sign-in), else the member's saved draft, else the defaults. */
export function initSession(setup: SessionSetup): FormState {
  const {definition, member, preview} = setup;
  const key = newSubmissionKey();
  if (!preview && setup.stashPrincipal) {
    const stashed = readStash(setup.slug, setup.placementKey, setup.stashPrincipal);
    if (stashed) return createFormState(decodeAnswers(definition.items, stashed, member, FRESH), key, 'restored');
  }
  if (!preview && definition.settings.allow_save_resume && member?.draft) {
    return resumeDraft(definition, member, member.draft, key);
  }
  return createFormState(initialAnswers(definition.items, member), key, null);
}

/** What a preview shows after "submitting": nothing is sent anywhere. */
export function previewResult(definition: FormDefinition): SubmitResult {
  return {
    id: 'preview',
    number: 0,
    submitted_at: new Date().toISOString(),
    confirmation: {
      type: definition.settings.confirmation_type,
      message: definition.settings.confirmation_message ?? '',
      redirect_url: '',
    },
    editable_until: null,
  };
}
