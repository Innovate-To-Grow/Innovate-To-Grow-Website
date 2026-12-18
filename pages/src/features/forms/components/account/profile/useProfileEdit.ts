import {useCallback, useMemo} from 'react';
import {applyVerifiedProfileUpdate, type VerifiedProfileField, type VerifiedProfileValues} from '@/features/auth';
import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import {UNSAVED_ACCOUNT_EDIT} from '../../extensions/extensionRules';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import type {FieldValue} from '../../state/model/formState';
import {errorCode, errorStatus, requestErrorMessage} from '../../verification/requestErrors';
import {
  accountValues,
  changesOf,
  contextKeyOf,
  draftProblem,
  editableParts,
  profileFromAccount,
  rebaseDraft,
} from './profileFields';
import {dropStepUpGrant, readStepUpGrant} from './stepUpGrant';

export interface ProfileEditState {
  open: boolean;
  draft: VerifiedProfileValues;
  /** The account's values when editing started (sent back as `expected`). */
  baseline: VerifiedProfileValues;
  /** The member is confirming it is them (the step-up). */
  confirming: boolean;
  saving: boolean;
  error: string | null;
  /** The account's values after someone else changed them meanwhile (shown so the member can decide). */
  conflict: VerifiedProfileValues | null;
  success: string | null;
}

const CLOSED: ProfileEditState = {
  open: false,
  draft: {},
  baseline: {},
  confirming: false,
  saving: false,
  error: null,
  conflict: null,
  success: null,
};

export const SAVED = 'Your account information has been updated.';
export const PREVIEW_SAVED = 'Preview: saving simulated. No account was changed.';
const CONFLICT =
  'Your account was changed somewhere else while you were editing. Its current values are shown below; check your change and choose Verify & Save again.';

const valuesFrom = (data: unknown, parts: VerifiedProfileField[]): VerifiedProfileValues => {
  const record = data && typeof data === 'object' ? (data as Record<string, unknown>) : {};
  return Object.fromEntries(parts.map((key) => [key, typeof record[key] === 'string' ? (record[key] as string).trim() : '']));
};

/**
 * Editing the account's own value from a form (name, organization, job title): the change is saved to the account at
 * once, after the member confirms it is them, whether or not the form is submitted. Until then the question holds a
 * marker that keeps the form from being submitted with an unsaved change. Cancel leaves the account unchanged.
 */
export function useProfileEdit(item: FormQuestionItem, member: FormMemberContext | null, onChange: (value: FieldValue) => void) {
  const {preview, memberId, patchMember, refreshAccount} = useFormExtension();
  const parts = useMemo(() => editableParts(item), [item]);
  const [state, setState] = useInstanceState<ProfileEditState>(`account:edit:${item.id}`, CLOSED);
  const current = accountValues(parts, member);

  const begin = () => setState({...CLOSED, open: true, draft: current, baseline: current});

  const setPart = (key: VerifiedProfileField, value: string) => {
    const base = state.open ? state : {...CLOSED, open: true, baseline: current, draft: current};
    const draft = {...base.draft, [key]: value};
    setState({...base, draft, error: null, success: null});
    onChange(changesOf(parts, draft, base.baseline).changed ? UNSAVED_ACCOUNT_EDIT : null);
  };

  const close = useCallback(
    (success: string | null) => {
      setState({...CLOSED, success});
      onChange(null);
    },
    [onChange, setState],
  );

  const apply = useCallback(
    async (grant: string) => {
      const {changes, expected} = changesOf(parts, state.draft, state.baseline);
      setState((now) => ({...now, saving: true, error: null}));
      if (preview) {
        patchMember({profile: profileFromAccount(state.draft, parts)});
        close(PREVIEW_SAVED);
        return;
      }
      try {
        const saved = await applyVerifiedProfileUpdate({grant, changes, expected});
        patchMember({profile: profileFromAccount(saved, parts)});
        close(SAVED);
        await refreshAccount();
      } catch (error: unknown) {
        const status = errorStatus(error);
        if (status === 403 && errorCode(error) === 'step_up_required') {
          dropStepUpGrant();
          setState((now) => ({...now, saving: false, confirming: true, error: 'Please confirm it is you again to save your change.'}));
          return;
        }
        if (status === 409 && errorCode(error) === 'profile_conflict') {
          const data = (error as {response: {data: {current?: unknown}}}).response.data;
          const keys = parts.map((part) => part.key);
          const latest = valuesFrom(data.current, keys);
          const draft = rebaseDraft(parts, state.draft, state.baseline, latest);
          patchMember({profile: Object.fromEntries(keys.map((key) => [contextKeyOf(key), latest[key] ?? '']))});
          setState((now) => ({...now, saving: false, confirming: false, draft, baseline: latest, conflict: latest, error: CONFLICT}));
          onChange(changesOf(parts, draft, latest).changed ? UNSAVED_ACCOUNT_EDIT : null);
          return;
        }
        const message = requestErrorMessage(error, "We couldn't save your change. Please try again.");
        setState((now) => ({...now, saving: false, confirming: false, error: message}));
      }
    },
    [close, onChange, parts, patchMember, preview, refreshAccount, setState, state.baseline, state.draft],
  );

  const save = () => {
    const problem = draftProblem(parts, state.draft);
    if (problem) {
      setState((now) => ({...now, error: problem}));
      return;
    }
    if (!changesOf(parts, state.draft, state.baseline).changed) {
      close(null);
      return;
    }
    const grant = preview ? null : readStepUpGrant(memberId);
    if (grant) void apply(grant);
    else setState((now) => ({...now, confirming: true, error: null, success: null}));
  };

  const cancel = () => close(null);
  const stopConfirming = () => setState((now) => ({...now, confirming: false}));

  return {parts, state, current, begin, setPart, save, cancel, apply, stopConfirming};
}

export type ProfileEdit = ReturnType<typeof useProfileEdit>;
