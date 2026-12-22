import {useCallback, useRef, type Dispatch} from 'react';
import {useNavigate} from 'react-router';
import {submitFormResponse, updateOwnResponse, type SubmitResult} from '@/features/forms/api';
import {clearedByUpdate, decodeValue, keepCompatibleAnswers} from '../model/answers';
import {encodeAnswers} from '../model/encode';
import type {FormAction, FormState} from '../model/formState';
import {needsFreshContactProof, needsVerification, questionsOf} from '../model/items';
import {firstPageWith} from '../model/pages';
import {failureMessage, parseFormError} from './errors';
import {followRedirect} from './redirect';
import {previewResult, type SessionSetup} from './sessionSetup';

const STATUS_CODES = new Set(['form_closed', 'form_full', 'form_not_open']);
const STALE_RELOAD_FAILED = 'This form was updated. Reload the page to see the latest version.';

async function deliver(setup: SessionSetup, state: FormState): Promise<SubmitResult> {
  const {definition, member, slug} = setup;
  if (setup.preview) return previewResult(definition);
  const answers = encodeAnswers(definition.items, state.answers, member);
  if (state.editingResponseId) {
    return updateOwnResponse(slug, state.editingResponseId, {version_id: definition.version.id, answers});
  }
  return submitFormResponse(slug, {
    version_id: definition.version.id,
    submission_key: state.submissionKey,
    source: setup.source ?? {kind: 'standalone'},
    answers,
  });
}

interface RecoverContext {
  setup: SessionSetup;
  state: FormState;
  dispatch: Dispatch<FormAction>;
  pageIndex: Record<string, number>;
}

async function recoverFromStale({setup, state, dispatch}: RecoverContext): Promise<void> {
  const fresh = await setup.reloadDefinition();
  // Still the version the server just refused (a cache in between): reviewing it again cannot help.
  if (!fresh || fresh.version.id === setup.definition.version.id) {
    dispatch({type: 'submit_failure', message: STALE_RELOAD_FAILED});
    return;
  }
  const attached = state.editingResponseId
    ? new Set(Object.values(state.attachedFiles ?? {}).flat().map((file) => file.upload_id)) : undefined;
  dispatch({
    type: 'load_answers',
    attachedFiles: state.attachedFiles,
    answers: keepCompatibleAnswers(setup.definition.items, fresh.items, state.answers, setup.member, attached),
    notice: 'stale',
    editingResponseId: state.editingResponseId,
    clearedQuestions: clearedByUpdate(setup.definition.items, fresh.items, state.answers, attached),
  });
}

/** Keep the chosen contact or typed value but let the visitor replace a rejected or expired proof. */
function clearRejectedProofs({setup, state, dispatch}: RecoverContext, ids: string[]) {
  for (const item of questionsOf(setup.definition.items)) {
    if (!ids.includes(item.id) || !(needsFreshContactProof(item) || needsVerification(item))) continue;
    const value = decodeValue(item, state.answers[item.id], setup.member, {keepProofs: false, keepFiles: false});
    if (value !== undefined) dispatch({type: 'change', id: item.id, value});
  }
}

/** Turns a failed submission into what the visitor sees, refreshing whatever the server said is out of date. */
async function recover(error: unknown, context: RecoverContext): Promise<void> {
  const {setup, dispatch, pageIndex} = context;
  const parsed = parseFormError(error);
  if (parsed.code === 'stale_version') {
    await recoverFromStale(context);
    return;
  }
  const message = failureMessage(error, parsed);
  if (STATUS_CODES.has(parsed.code) || parsed.status === 404) {
    dispatch({type: 'submit_failure', message});
    void setup.reloadDefinition();
    return;
  }
  // The account changed, or a response already exists (another tab): show the member's current state.
  if (parsed.code === 'account_value_changed' || parsed.code === 'already_submitted') setup.reloadMember();
  const known = Object.fromEntries(Object.entries(parsed.fieldErrors).filter(([id]) => id in pageIndex));
  const ids = Object.keys(known);
  if (parsed.code === 'verification_required') clearRejectedProofs(context, ids);
  const unplaced = Object.entries(parsed.fieldErrors).filter(([id]) => !(id in pageIndex)).flatMap(([, list]) => list);
  dispatch({
    type: 'submit_failure',
    message: ids.length && !unplaced.length ? null : [message, ...unplaced].join(' '),
    fieldErrors: known,
    page: firstPageWith(ids, pageIndex) ?? undefined,
    signInRequired: parsed.code === 'login_required' || parsed.status === 401,
  });
}

/**
 * Sends the answers once at a time (a second click while one is in flight does nothing), reusing the same
 * submission key for every retry so the server can recognise a repeat of a request it already accepted.
 */
export function useSubmission(
  setup: SessionSetup,
  state: FormState,
  dispatch: Dispatch<FormAction>,
  pageIndex: Record<string, number>,
) {
  const navigate = useNavigate();
  const inFlight = useRef(false);

  const send = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    dispatch({type: 'submit_start'});
    try {
      const result = await deliver(setup, state);
      dispatch({type: 'submit_success', result});
      if (!setup.preview && result.confirmation.type === 'redirect') {
        followRedirect(result.confirmation.redirect_url, (path) => void navigate(path));
      }
    } catch (error: unknown) {
      await recover(error, {setup, state, dispatch, pageIndex});
    } finally {
      inFlight.current = false;
    }
  }, [dispatch, navigate, pageIndex, setup, state]);

  return {send};
}
