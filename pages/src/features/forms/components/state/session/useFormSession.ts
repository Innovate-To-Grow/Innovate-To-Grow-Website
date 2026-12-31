import {useCallback, useEffect, useMemo, useReducer, useState} from 'react';
import type {FormItem} from '@/features/forms/api';
import {initialAnswers} from '../model/answers';
import {formReducer, type FieldValue, type FormState} from '../model/formState';
import {isQuestion} from '../model/items';
import {firstPageWith, pageIndexById, splitPages} from '../model/pages';
import {validateAnswers} from '../rules/validate';
import {initSession, newSubmissionKey, type SessionSetup} from './sessionSetup';
import {clearStash} from './stash';
import {useSavedProgress} from './useSavedProgress';
import {useSubmission} from './useSubmission';

/** Messages shown under each question: client errors once its page was tried, plus the server's own. */
function visibleErrors(
  state: FormState,
  clientErrors: Record<string, string>,
  pageIndex: Record<string, number>,
): Record<string, string[]> {
  const errors: Record<string, string[]> = {};
  for (const [id, page] of Object.entries(pageIndex)) {
    const messages = state.attemptedPages.includes(page) && clientErrors[id] ? [clientErrors[id]] : [];
    for (const message of state.serverErrors[id] ?? []) if (!messages.includes(message)) messages.push(message);
    if (messages.length) errors[id] = messages;
  }
  return errors;
}

const idsOn = (page: FormItem[] | undefined): string[] => (page ?? []).filter(isQuestion).map((item) => item.id);

/** One form instance's state: answers, pages, validation, submission, saved progress and focus requests. */
export function useFormSession(setup: SessionSetup) {
  const [state, dispatch] = useReducer(formReducer, setup, initSession);
  const {definition, member, slug, placementKey, preview, stashPrincipal} = setup;
  const items = definition.items;
  const pages = useMemo(() => splitPages(items), [items]);
  const pageIndex = useMemo(() => pageIndexById(pages), [pages]);
  const clientErrors = useMemo(() => validateAnswers(items, state.answers, member), [items, state.answers, member]);
  const errors = useMemo(() => visibleErrors(state, clientErrors, pageIndex), [state, clientErrors, pageIndex]);
  const page = Math.min(state.page, pages.length - 1);

  // A stash is read once, when the session starts, and then dropped so no later visitor in this tab gets it.
  // A session that started before sign-in state was known never read it, so it leaves it for the next one.
  const [readerPrincipal] = useState(stashPrincipal);
  useEffect(() => {
    if (!preview && readerPrincipal) clearStash(slug, placementKey);
  }, [placementKey, preview, readerPrincipal, slug]);

  const submission = useSubmission(setup, state, dispatch, pageIndex);
  const progress = useSavedProgress(setup, state, dispatch);
  const {clearStatus, status} = progress;

  const change = useCallback((id: string, value: FieldValue) => dispatch({type: 'change', id, value}), []);
  const back = useCallback(() => dispatch({type: 'go_to_page', page: Math.max(0, page - 1)}), [page]);

  const next = useCallback(() => {
    if (idsOn(pages[page]).some((id) => clientErrors[id])) {
      dispatch({type: 'invalid', page, pages: [page]});
      return;
    }
    dispatch({type: 'go_to_page', page: Math.min(pages.length - 1, page + 1)});
  }, [clientErrors, page, pages]);

  const submit = useCallback(() => {
    if (state.phase !== 'editing' || status.kind === 'busy') return;
    clearStatus();
    const failing = Object.keys(clientErrors);
    if (failing.length) {
      dispatch({type: 'invalid', page: firstPageWith(failing, pageIndex) ?? page, pages: pages.map((_, index) => index)});
      return;
    }
    void submission.send();
  }, [clearStatus, clientErrors, page, pageIndex, pages, status.kind, state.phase, submission]);

  const startOver = useCallback(() => {
    clearStatus();
    dispatch({type: 'reset', answers: initialAnswers(items, member), submissionKey: newSubmissionKey()});
  }, [clearStatus, items, member]);

  return {state, dispatch, pages, page, errors, change, back, next, submit, startOver, progress};
}

export type FormSessionApi = ReturnType<typeof useFormSession>;
