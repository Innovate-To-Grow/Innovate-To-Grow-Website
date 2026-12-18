import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import {formatNationalInputDisplay, nationalInputMaxLength, parsePhoneInputToNationalDigits} from '@/lib/format/phoneInput';
import {useFormExtension} from '../../extensions/extensionContext';
import {joinIds} from '../../fields/shell/fieldTypes';
import {CodeStep} from '../../verification/CodeStep';
import {keepEnterInside} from '../../verification/inlineStep';
import {TermsCheckbox} from './TermsCheckbox';
import {useAddContact} from './useAddContact';

interface AddContactPanelProps {
  item: FormQuestionItem;
  member: FormMemberContext | null;
  idBase: string;
  onCreated: (contactId: string) => void;
  onAdded: (contactId: string) => void;
  onClose: () => void;
}

const PREVIEW_NOTE = 'Preview: verification simulated. Nothing is added to an account; enter any 6 digits.';

/** "Add New Email Address" / "Add New Phone Number": what it does to the account first, then add, verify and select. */
export const AddContactPanel = ({item, member, idBase, onCreated, onAdded, onClose}: AddContactPanelProps) => {
  const {preview} = useFormExtension();
  const {kind, state, flow, start, cancel, update} = useAddContact({item, member, onCreated, onAdded, onClose});
  const isEmail = kind === 'email';
  const inputId = `${idBase}-input`;
  const titleId = `${idBase}-title`;
  const errorId = `${idBase}-error`;
  const noticeId = `${idBase}-notice`;
  const sending = flow.state.phase === 'sending';
  const codeSent = flow.state.phase !== 'idle' && !(sending && flow.state.sends === 0);
  const locked = sending || state.pendingId !== null;
  return (
    <div className="dynamic-form-inline-panel" role="group" aria-labelledby={titleId}>
      <p className="dynamic-form-inline-title" id={titleId}>
        {isEmail ? 'Add a new email address' : 'Add a new phone number'}
      </p>
      <p className="itg-field-hint dynamic-form-account-notice" id={noticeId}>
        {isEmail ? 'This email address will be added to your account.' : 'This phone number will be added to your account.'}{' '}
        {isEmail
          ? 'Verification will also mark this email as verified in your account.'
          : 'Verification will also mark this phone number as verified in your account.'}
      </p>
      {codeSent ? (
        <CodeStep
          flow={flow}
          idBase={`${idBase}-code`}
          sentText={preview ? `Preview: a code would be sent to ${flow.state.destination}.` : `We sent a code to ${flow.state.destination}.`}
          note={preview ? <p className="itg-field-hint dynamic-form-preview-hint">{PREVIEW_NOTE}</p> : null}
          onCancel={cancel}
        />
      ) : (
        <div className="dynamic-form-add-contact" onKeyDown={keepEnterInside(start)}>
          <label className="itg-label" htmlFor={inputId}>
            {isEmail ? 'New email address' : 'New phone number (US only)'}
          </label>
          <input
            id={inputId}
            className="itg-input dynamic-form-input"
            type={isEmail ? 'email' : 'tel'}
            inputMode={isEmail ? 'email' : 'numeric'}
            autoComplete={isEmail ? 'email' : 'tel-national'}
            maxLength={isEmail ? 254 : nationalInputMaxLength()}
            value={isEmail ? state.input : formatNationalInputDisplay(state.input)}
            readOnly={state.pendingId !== null}
            disabled={sending}
            aria-describedby={joinIds(noticeId, flow.state.error && errorId)}
            onChange={(event) =>
              update({input: isEmail ? event.target.value : parsePhoneInputToNationalDigits(event.target.value)})
            }
          />
          {isEmail ? null : (
            <TermsCheckbox
              id={`${idBase}-terms`}
              checked={state.termsAccepted}
              disabled={locked}
              onChange={(termsAccepted) => update({termsAccepted})}
            />
          )}
          {flow.state.error ? (
            <p className="itg-error dynamic-form-inline-error" id={errorId} role="alert">
              {flow.state.error}
            </p>
          ) : null}
          <div className="dynamic-form-inline-actions">
            <button type="button" className="itg-btn itg-btn-primary" onClick={start} disabled={sending} aria-describedby={noticeId}>
              {sending ? 'Sending…' : state.pendingId ? 'Send code' : 'Add & send code'}
            </button>
            <button type="button" className="itg-btn itg-btn-text" onClick={cancel} disabled={sending}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
