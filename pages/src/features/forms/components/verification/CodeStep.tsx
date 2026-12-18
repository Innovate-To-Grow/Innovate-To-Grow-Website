import type {ReactNode} from 'react';
import {CodeInput} from '@/features/auth';
import {joinIds} from '../fields/shell/fieldTypes';
import {keepEnterInside} from './inlineStep';
import type {CodeFlow} from './useCodeFlow';
import {useSecondsUntil} from './useSecondsUntil';

interface CodeStepProps {
  flow: CodeFlow;
  /** Prefix of this step's DOM ids (unique per instance and question). */
  idBase: string;
  /** What was sent, e.g. "We sent a code to j•••@ucmerced.edu." */
  sentText: string;
  /** Extra line, such as the preview note. */
  note?: ReactNode;
  onCancel: () => void;
  verifyLabel?: string;
}

/** The code-entry step shared by every verification: code, Verify, Resend with countdown, expiry and Cancel. */
export const CodeStep = ({flow, idBase, sentText, note, onCancel, verifyLabel = 'Verify'}: CodeStepProps) => {
  const {state} = flow;
  const resendIn = useSecondsUntil(state.resendAt);
  const expiresIn = useSecondsUntil(state.expiresAt);
  const expired = state.expiresAt !== null && expiresIn === 0;
  // 'verified': the code was accepted and what it authorizes (an account save, adding a contact) is under way, so it
  // can no longer be cancelled.
  const checking = state.phase === 'verifying' || state.phase === 'verified';
  const busy = checking || state.phase === 'sending';
  const codeId = `${idBase}-code`;
  const statusId = `${idBase}-status`;
  const errorId = `${idBase}-error`;
  return (
    <div className="dynamic-form-code-step" onKeyDown={keepEnterInside(() => void flow.submit())}>
      <p className="itg-field-hint dynamic-form-code-status" id={statusId} role="status">
        {expired
          ? 'This code has expired. Send a new code.'
          : `${sentText}${state.sends > 1 ? ' A new code was sent.' : ''} The code expires in 10 minutes.`}
      </p>
      {note}
      <label className="itg-label dynamic-form-code-label" htmlFor={codeId}>
        Verification code
      </label>
      <CodeInput
        id={codeId}
        ariaLabel="Verification code"
        value={state.code}
        onChange={flow.setCode}
        disabled={busy || expired}
        className="dynamic-form-code-input"
        autoFocus
        describedBy={joinIds(statusId, state.error && errorId)}
      />
      {state.error ? (
        <p className="itg-error dynamic-form-inline-error" id={errorId} role="alert">
          {state.error}
        </p>
      ) : null}
      <div className="dynamic-form-inline-actions">
        <button
          type="button"
          className="itg-btn itg-btn-primary"
          onClick={() => void flow.submit()}
          disabled={busy || expired || state.code.length !== 6}
        >
          {checking ? 'Verifying…' : verifyLabel}
        </button>
        <button
          type="button"
          className="itg-btn itg-btn-outline"
          onClick={() => void flow.sendCode()}
          disabled={busy || resendIn > 0}
        >
          {state.phase === 'sending' ? 'Sending…' : resendIn > 0 ? `Resend code (${resendIn}s)` : 'Resend code'}
        </button>
        <button type="button" className="itg-btn itg-btn-text" onClick={onCancel} disabled={checking}>
          Cancel
        </button>
      </div>
    </div>
  );
};
