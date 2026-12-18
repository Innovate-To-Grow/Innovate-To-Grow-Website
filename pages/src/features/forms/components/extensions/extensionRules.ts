import {useEffect, useRef} from 'react';
import type {FormItem, FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import type {FieldValue, FormAnswers} from '../state/model/formState';
import {isMemberProfile, needsVerification, questionsOf} from '../state/model/items';
import {hasProof, verificationError, verifiedAnswer} from '../verification/contactMatch';
import {useFormExtension} from './extensionContext';

// Work a question still has in progress is kept in its answer as a marker, so the form's own validation (which only
// sees answers) refuses to move on or submit until it is done. A submission never carries one (its page cannot be
// left and the form cannot be submitted), and a restored draft or stash never brings file or account answers back.

/** An upload still in flight (`pending:<local key>`) or one that failed (`failed:<local key>`), in a file answer. */
export const PENDING_UPLOAD = 'pending:';
export const FAILED_UPLOAD = 'failed:';
/** An account-linked answer whose inline account edit is open with unsaved changes. */
export const UNSAVED_ACCOUNT_EDIT = 'unsaved-account-edit';

const startsWith = (value: FieldValue, prefix: string): boolean =>
  Array.isArray(value) && value.some((entry) => entry.startsWith(prefix));

/** Unfinished work in a question (uploads, an account edit): it must be finished first. Never replaced by custom text. */
export function pendingWorkError(item: FormQuestionItem, value: FieldValue): string | null {
  if (item.type === 'file_upload') {
    if (startsWith(value, PENDING_UPLOAD)) return 'Wait for your files to finish uploading.';
    if (startsWith(value, FAILED_UPLOAD)) return 'Remove or retry the files that could not be uploaded.';
    return null;
  }
  if (isMemberProfile(item) && value === UNSAVED_ACCOUNT_EDIT) {
    return 'Save your change to your account with Verify & Save, or cancel it.';
  }
  return null;
}

/** A typed email/phone that needs verification but has no proof yet (and is not a verified account contact). */
export function proofError(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  return needsVerification(item) ? verificationError(item, value, member) : null;
}

/** The answers that belonged to the previous visitor: proofs, uploads and open account edits are theirs only. */
export function principalBoundResets(items: FormItem[], answers: FormAnswers): Array<[string, FieldValue]> {
  const resets: Array<[string, FieldValue]> = [];
  for (const item of questionsOf(items)) {
    const value = answers[item.id] ?? null;
    if (isMemberProfile(item) && (item.type === 'email' || item.type === 'phone')) {
      resets.push([item.id, {contact_id: null}]);
    } else if (needsVerification(item) && hasProof(verifiedAnswer(value))) {
      resets.push([item.id, {value: verifiedAnswer(value).value ?? ''}]);
    } else if (item.type === 'file_upload' && Array.isArray(value) && value.length) {
      resets.push([item.id, []]);
    } else if (isMemberProfile(item) && value === UNSAVED_ACCOUNT_EDIT) {
      resets.push([item.id, null]);
    }
  }
  return resets;
}

/**
 * When the visitor signs in or out while a session is open, its proofs and uploads (bound by the server to whoever
 * made them) and open account edits are dropped from the answers, on every page. Other answers are kept.
 */
export function usePrincipalBoundAnswers(
  items: FormItem[],
  answers: FormAnswers,
  change: (id: string, value: FieldValue) => void,
): void {
  const {memberId} = useFormExtension();
  const previous = useRef(memberId);
  useEffect(() => {
    if (previous.current === memberId) return;
    previous.current = memberId;
    for (const [id, value] of principalBoundResets(items, answers)) change(id, value);
  }, [answers, change, items, memberId]);
}
