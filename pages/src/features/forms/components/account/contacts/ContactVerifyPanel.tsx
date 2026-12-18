import {useFormExtension} from '../../extensions/extensionContext';
import {CodeStep} from '../../verification/CodeStep';
import type {ContactRow} from './contactList';
import {useContactVerify, type ContactKind} from './useContactVerify';

interface ContactVerifyPanelProps {
  itemId: string;
  kind: ContactKind;
  row: ContactRow;
  idBase: string;
  onVerified: (contactId: string) => void;
  onClose: () => void;
}

const PREVIEW_NOTE = 'Preview: verification simulated. No code was sent; enter any 6 digits.';

/** Verify one of the member's unverified contacts without leaving the form (the account records the result). */
export const ContactVerifyPanel = ({itemId, kind, row, idBase, onVerified, onClose}: ContactVerifyPanelProps) => {
  const {preview} = useFormExtension();
  const flow = useContactVerify({storeKey: `account:verify:${itemId}:${row.id}`, kind, contactId: row.id, onVerified});
  const titleId = `${idBase}-title`;
  const noticeId = `${idBase}-notice`;
  const sending = flow.state.phase === 'sending';
  const codeSent = flow.state.phase !== 'idle' && !(sending && flow.state.sends === 0);
  const cancel = () => {
    flow.reset();
    onClose();
  };
  return (
    <div className="dynamic-form-inline-panel" role="group" aria-labelledby={titleId}>
      <p className="dynamic-form-inline-title" id={titleId}>
        Verify {row.text}
      </p>
      <p className="itg-field-hint dynamic-form-account-notice" id={noticeId}>
        {kind === 'email'
          ? 'Verification will also mark this email as verified in your account.'
          : 'Verification will also mark this phone number as verified in your account.'}
      </p>
      {codeSent ? (
        <CodeStep
          flow={flow}
          idBase={`${idBase}-code`}
          sentText={preview ? `Preview: a code would be sent to ${row.text}.` : `We sent a code to ${row.text}.`}
          note={preview ? <p className="itg-field-hint dynamic-form-preview-hint">{PREVIEW_NOTE}</p> : null}
          onCancel={cancel}
        />
      ) : (
        <div className="dynamic-form-inline-actions">
          <button
            type="button"
            className="itg-btn itg-btn-primary"
            onClick={() => void flow.sendCode()}
            disabled={sending}
            aria-describedby={noticeId}
          >
            {sending ? 'Sending…' : 'Send code'}
          </button>
          <button type="button" className="itg-btn itg-btn-text" onClick={cancel} disabled={sending}>
            Cancel
          </button>
          {flow.state.error ? (
            <p className="itg-error dynamic-form-inline-error" role="alert">
              {flow.state.error}
            </p>
          ) : null}
        </div>
      )}
    </div>
  );
};
