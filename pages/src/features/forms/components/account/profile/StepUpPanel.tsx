import {useEffect, useRef} from 'react';
import {Link} from 'react-router';
import type {FormTrustedChannel} from '@/features/forms/api';
import {useFormExtension} from '../../extensions/extensionContext';
import {CodeStep} from '../../verification/CodeStep';
import {useStepUp} from './useStepUp';

interface StepUpPanelProps {
  itemId: string;
  idBase: string;
  channels: FormTrustedChannel[];
  /** Why the member is asked again (e.g. the grant ran out), if anything. */
  reason: string | null;
  onGrant: (grant: string) => void | Promise<void>;
  onCancel: () => void;
}

const PREVIEW_NOTE = 'Preview: verification simulated. No code was sent; enter any 6 digits.';

/** "Confirm it's you": choose a verified email address or phone number, receive a code, enter it. */
export const StepUpPanel = ({itemId, idBase, channels, reason, onGrant, onCancel}: StepUpPanelProps) => {
  const {preview} = useFormExtension();
  const {flow, channel, choose} = useStepUp({storeKey: `account:step-up:${itemId}`, channels, onGrant});
  const titleId = `${idBase}-title`;
  const panel = useRef<HTMLDivElement>(null);
  const sending = flow.state.phase === 'sending';
  const codeSent = flow.state.phase !== 'idle' && !(sending && flow.state.sends === 0);
  const cancel = () => {
    flow.reset();
    onCancel();
  };

  useEffect(() => {
    panel.current?.focus();
  }, []);

  return (
    <div className="dynamic-form-inline-panel dynamic-form-step-up" role="dialog" aria-labelledby={titleId} tabIndex={-1} ref={panel}>
      <p className="dynamic-form-inline-title" id={titleId}>
        Confirm it&apos;s you
      </p>
      {reason ? (
        <p className="itg-error dynamic-form-inline-error" role="alert">
          {reason}
        </p>
      ) : null}
      {channels.length === 0 ? (
        <>
          <p className="itg-field-hint">
            To change your account from a form, your account needs a verified email address or phone number to send a
            code to. Verify one on your account page, then come back and try again.
          </p>
          <div className="dynamic-form-inline-actions">
            <Link className="itg-btn itg-btn-outline" to="/account" target="_blank" rel="noopener">
              Open your account
            </Link>
            <button type="button" className="itg-btn itg-btn-text" onClick={cancel}>
              Cancel
            </button>
          </div>
        </>
      ) : codeSent ? (
        <CodeStep
          flow={flow}
          idBase={`${idBase}-code`}
          sentText={preview ? `Preview: a code would be sent to ${flow.state.destination}.` : `We sent a code to ${flow.state.destination}.`}
          note={preview ? <p className="itg-field-hint dynamic-form-preview-hint">{PREVIEW_NOTE}</p> : null}
          onCancel={cancel}
          verifyLabel="Verify & Save"
        />
      ) : (
        <fieldset className="dynamic-form-step-up-channels">
          <legend className="itg-field-hint">We&apos;ll send a code to the email address or phone number you choose.</legend>
          {channels.map((option) => (
            <label className="dynamic-form-choice" htmlFor={`${idBase}-${option.contact_id}`} key={option.contact_id}>
              <input
                id={`${idBase}-${option.contact_id}`}
                type="radio"
                name={`${idBase}-channel`}
                checked={channel?.contact_id === option.contact_id}
                disabled={sending}
                onChange={() => choose(option.contact_id)}
              />
              <span>
                {option.kind === 'email' ? 'Email' : 'Text message'} to {option.masked}
              </span>
            </label>
          ))}
          {flow.state.error ? (
            <p className="itg-error dynamic-form-inline-error" role="alert">
              {flow.state.error}
            </p>
          ) : null}
          <div className="dynamic-form-inline-actions">
            <button type="button" className="itg-btn itg-btn-primary" onClick={() => void flow.sendCode()} disabled={sending}>
              {sending ? 'Sending…' : 'Send code'}
            </button>
            <button type="button" className="itg-btn itg-btn-text" onClick={cancel} disabled={sending}>
              Cancel
            </button>
          </div>
        </fieldset>
      )}
    </div>
  );
};
