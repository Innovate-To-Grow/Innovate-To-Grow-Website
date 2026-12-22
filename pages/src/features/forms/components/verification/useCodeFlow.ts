import {useCallback, useRef} from 'react';
import {useInstanceState} from '../extensions/extensionContext';
import {isCancelled, requestErrorMessage, retryAt} from './requestErrors';

/** Codes may be resent this long after the last send (the server's cooldown is the same). */
export const RESEND_SECONDS = 60;
/** A code is accepted this long after it was sent (the server keeps the authoritative expiry). */
export const CODE_TTL_SECONDS = 10 * 60;
const SIX_DIGITS = /^\d{6}$/;

export type CodePhase = 'idle' | 'sending' | 'sent' | 'verifying' | 'verified';

export interface CodeFlowState {
  phase: CodePhase;
  challengeId: string | null;
  /** Where the code went, as the visitor may see it (a masked or typed address). */
  destination: string;
  code: string;
  /** When a new code may be requested, and when the current one expires (epoch ms). */
  resendAt: number | null;
  expiresAt: number | null;
  error: string | null;
  /** Number of successful sends, including resends. */
  sends: number;
}

export const IDLE_FLOW: CodeFlowState = {
  phase: 'idle',
  challengeId: null,
  destination: '',
  code: '',
  resendAt: null,
  expiresAt: null,
  error: null,
  sends: 0,
};

export interface SentCode {
  challengeId?: string | null;
  destination?: string;
}

export interface CodeFlowOptions<T> {
  /** Instance memory key: the flow survives moving between pages of the form. */
  storeKey: string;
  send: () => Promise<SentCode>;
  verify: (code: string, challengeId: string | null) => Promise<T>;
  onVerified: (result: T) => void | Promise<void>;
}

/**
 * One code verification: send (and resend after a cooldown), enter the 6-digit code before it expires, verify,
 * retry after a wrong code, or cancel. Requests are made only on the visitor's explicit action.
 */
export function useCodeFlow<T>({storeKey, send, verify, onVerified}: CodeFlowOptions<T>) {
  const [state, setState] = useInstanceState<CodeFlowState>(storeKey, IDLE_FLOW);

  // A reset can happen while sending or checking a code (including a change of selected contact).
  const revision = useRef(0);
  const sendCode = useCallback(async () => {
    if (state.phase === 'sending' || state.phase === 'verifying') return;
    const sentAt = revision.current;
    const previous = state;
    setState((current) => ({...current, phase: 'sending', error: null}));
    try {
      const sent = await send();
      if (sentAt !== revision.current) return;
      const now = Date.now();
      setState((current) => ({
        ...current,
        phase: 'sent',
        challengeId: sent.challengeId ?? null,
        destination: sent.destination ?? current.destination,
        code: '',
        resendAt: now + RESEND_SECONDS * 1000,
        expiresAt: now + CODE_TTL_SECONDS * 1000,
        error: null,
        sends: current.sends + 1,
      }));
    } catch (error: unknown) {
      if (sentAt !== revision.current) return;
      if (isCancelled(error)) {
        setState(previous);
        return;
      }
      setState((current) => ({
        ...current,
        phase: previous.phase === 'idle' ? 'idle' : 'sent',
        resendAt: retryAt(error) ?? current.resendAt,
        error: requestErrorMessage(error, "We couldn't send a code. Please try again."),
      }));
    }
  }, [send, setState, state]);

  const setCode = useCallback(
    (code: string) => setState((current) => ({...current, code, error: null})),
    [setState],
  );

  const submit = useCallback(async () => {
    if (state.phase !== 'sent') return;
    if (!SIX_DIGITS.test(state.code)) {
      setState((current) => ({...current, error: 'Enter the 6-digit code.'}));
      return;
    }
    if (state.expiresAt !== null && Date.now() >= state.expiresAt) {
      setState((current) => ({...current, error: 'This code has expired. Send a new code.'}));
      return;
    }
    setState((current) => ({...current, phase: 'verifying', error: null}));
    const checkedAt = revision.current;
    let result: T;
    try {
      result = await verify(state.code, state.challengeId);
      if (checkedAt !== revision.current) return;
    } catch (error: unknown) {
      if (checkedAt !== revision.current) return;
      setState((current) => ({
        ...current,
        phase: 'sent',
        error: requestErrorMessage(error, 'That code did not work. Check it and try again, or send a new code.'),
      }));
      return;
    }
    // The code is spent: the flow starts over once the caller has used the result.
    setState((current) => ({...current, phase: 'verified', code: '', error: null}));
    try {
      await onVerified(result);
      setState(IDLE_FLOW);
    } catch (error: unknown) {
      setState({...IDLE_FLOW, error: requestErrorMessage(error, 'Something went wrong. Please try again.')});
    }
  }, [onVerified, setState, state, verify]);

  const reset = useCallback(() => {
    revision.current += 1;
    setState(IDLE_FLOW);
  }, [setState]);
  /** Shows a problem found before anything was sent (e.g. an invalid address). */
  const fail = useCallback((error: string) => setState((current) => ({...current, error})), [setState]);

  return {state, sendCode, setCode, submit, reset, fail};
}

export type CodeFlow = ReturnType<typeof useCodeFlow>;
