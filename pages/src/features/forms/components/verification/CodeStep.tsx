import {CodeInput} from '@/features/auth';
import {joinIds} from '../fields/shell/fieldTypes';
import {keepEnterInside} from './inlineStep';
import type {CodeFlow} from './useCodeFlow';
import {useSecondsUntil} from './useSecondsUntil';
import '../fields/shell/codeStep.css';

interface CodeStepProps {
  flow: CodeFlow;
  /** Prefix of this step's DOM ids (unique per instance and question). */
  idBase: string;
  statusId?: string;
  /** A formatted or masked destination, e.g. "j•••@ucmerced.edu". */
  destination: string;
  previewNote?: string;
  onCancel: () => void;
  verifyLabel?: string;
}

/** The code-entry step shared by every verification: code, Verify, Resend with countdown, expiry and Cancel. */
export const CodeStep = ({flow, idBase, statusId: noteId, destination, previewNote, onCancel, verifyLabel = 'Verify'}: CodeStepProps) => {
  const {state} = flow;
  const resendIn = useSecondsUntil(state.resendAt);
  const expiresIn = useSecondsUntil(state.expiresAt);
  const expired = state.expiresAt !== null && expiresIn === 0;
  // 'verified': the code was accepted and what it authorizes (an account save, adding a contact) is under way, so it
  // can no longer be cancelled.
  const checking = state.phase === 'verifying' || state.phase === 'verified';
  const busy = checking || state.phase === 'sending';
  const codeId = `${idBase}-code`;
  const statusId = noteId ?? `${idBase}-status`;
  const sentText = previewNote
    ? `Preview: a code would be sent to ${destination}.`
    : `We sent a${state.sends > 1 ? ' new' : ''} code to ${destination}.`;
  const errorId = `${idBase}-error`;
  return (
    <div className="dynamic-form-code-step" onKeyDown={keepEnterInside(() => void flow.submit())}>
      <p className="itg-field-hint dynamic-form-code-status" id={statusId} role="status">
        {expired
          ? 'This code has expired. Send a new code.'
          : `${sentText} The code expires in 10 minutes.`}
      </p>
      {previewNote ? <p className="itg-field-hint dynamic-form-preview-hint">{previewNote}</p> : null}
      <label className="itg-label dynamic-form-code-label" htmlFor={codeId}>
        Verification code
      </label>
      <div className="dynamic-form-code-row">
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
        <button
          type="button"
          className="itg-btn itg-btn-primary"
          onClick={() => void flow.submit()}
          disabled={busy || expired || state.code.length !== 6}
        >
          {checking ? 'Verifying…' : verifyLabel}
        </button>
      </div>
      {state.error ? (
        <p className="itg-error dynamic-form-inline-error" id={errorId} role="alert">
          {state.error}
        </p>
      ) : null}
      <div className="dynamic-form-code-actions">
        <button
          type="button"
          className="itg-btn itg-btn-text"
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
