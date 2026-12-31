import {useCallback, useState, type Dispatch} from 'react';
import {deleteDraft, fetchOwnResponse, saveDraft} from '@/features/forms/api';
import {pendingWorkError} from '../../extensions/extensionRules';
import {decodeAnswers, initialAnswers} from '../model/answers';
import {encodeDraftAnswers} from '../model/encode';
import type {FormAction, FormState} from '../model/formState';
import {questionsOf} from '../model/items';
import {NETWORK_MESSAGE, parseFormError} from './errors';
import type {SessionSetup} from './sessionSetup';

export type ProgressStatus =
  | {kind: 'idle'}
  | {kind: 'busy'}
  | {kind: 'error'; message: string; denied?: 'edit' | 'form'};

const IDLE: ProgressStatus = {kind: 'idle'};

function progressError(error: unknown, fallback: string): ProgressStatus {
  return {kind: 'error', message: parseFormError(error).status === null ? NETWORK_MESSAGE : fallback};
}

/**
 * The signed-in owner's saved progress (save / discard a private draft) and editing of their own submitted
 * response. Previews never reach the network: these actions are not offered there.
 */
export function useSavedProgress(setup: SessionSetup, state: FormState, dispatch: Dispatch<FormAction>) {
  const [status, setStatus] = useState<ProgressStatus>(IDLE);
  const {definition, member, slug} = setup;
  const signedIn = !setup.preview && Boolean(member);
  const canSaveDraft = signedIn && definition.settings.allow_save_resume && !state.editingResponseId;
  const canEdit = signedIn && definition.settings.allow_response_editing && !(status.kind === 'error' && status.denied);
  const clearStatus = useCallback(() => setStatus(IDLE), []);

  const save = useCallback(async () => {
    for (const item of questionsOf(definition.items)) {
      if (item.type !== 'file_upload') continue;
      const message = pendingWorkError(item, state.answers[item.id]);
      if (message) {
        setStatus({kind: 'error', message});
        return;
      }
    }
    setStatus({kind: 'busy'});
    try {
      const draft = await saveDraft(slug, {
        version_id: definition.version.id,
        submission_key: state.submissionKey,
        answers: encodeDraftAnswers(definition.items, state.answers, member),
      });
      setStatus(IDLE);
      dispatch({type: 'notice', notice: 'draft_saved', clearedQuestions: draft.unavailable_file_fields});
    } catch (error: unknown) {
      setStatus(parseFormError(error).code === 'already_submitted'
        ? {kind: 'error', message: 'This response has already been submitted. Reload the page to view it.'}
        : progressError(error, "We couldn't save your progress. Please try again."));
    }
  }, [definition, dispatch, member, slug, state.answers, state.submissionKey]);

  const discard = useCallback(async () => {
    setStatus({kind: 'busy'});
    try {
      await deleteDraft(slug);
      setStatus(IDLE);
      dispatch({type: 'load_answers', answers: initialAnswers(definition.items, member), notice: 'draft_discarded'});
    } catch (error: unknown) {
      setStatus(progressError(error, "We couldn't discard your saved progress. Please try again."));
    }
  }, [definition.items, dispatch, member, slug]);

  const editResponse = useCallback(async (responseId: string) => {
    setStatus({kind: 'busy'});
    try {
      const response = await fetchOwnResponse(slug, responseId);
      if (response.form_open === false) {
        setStatus({kind: 'error', denied: 'form', message: 'This form is no longer accepting responses or edits.'});
        return;
      }
      if (!response.can_edit) {
        setStatus({kind: 'error', denied: 'edit', message: 'This response can no longer be edited.'});
        return;
      }
      const sameVersion = response.version?.id === definition.version.id;
      const answers = decodeAnswers(definition.items, response.answers ?? {}, member, {
        keepProofs: false,
        keepFiles: true,
        keepConsent: sameVersion,
        editing: true,
        verifiedFields: response.verified_fields,
      });
      setStatus(IDLE);
      dispatch({type: 'load_answers', answers, notice: 'editing', editingResponseId: response.id, attachedFiles: response.files});
    } catch (error: unknown) {
      setStatus(progressError(error, 'This response can no longer be edited.'));
    }
  }, [definition, dispatch, member, slug]);

  return {status, canSaveDraft, canEdit, clearStatus, save, discard, editResponse};
}
