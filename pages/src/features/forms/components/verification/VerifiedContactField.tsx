import {useLayoutEffect} from 'react';
import {formatNationalInputDisplay} from '@/lib/format/phoneInput';
import {TextInputField} from '../fields/text/TextInputField';
import {joinIds, type FieldControlProps} from '../fields/shell/fieldTypes';
import {CodeStep} from './CodeStep';
import {hasContactProof, hasProof, previouslyVerified, verifiedAnswer, verifiedOnAccount} from './contactMatch';
import {useFormVerification} from './useFormVerification';

const PREVIEW_NOTE = 'Preview: verification simulated. No code was sent; enter any 6 digits.';

interface VerifiedContactProps extends FieldControlProps {
  /** The selected, already verified account contact when the form asks for its own code. */
  contact?: {id: string; destination: string};
}

function verificationNote(props: VerifiedContactProps, proven: boolean, onAccount: boolean, shown: string | null): string {
  const {item, contact, preview} = props;
  const isEmail = item.type !== 'phone';
  const noun = isEmail ? 'email address' : 'phone number';
  if (contact && proven) return `This ${noun} is verified for this form.`;
  if (proven) return `This ${noun} is verified.`;
  if (onAccount) return `This ${noun} is already verified.`;
  if (preview) return 'Preview: verification is simulated.';
  if (contact) return `This form requires a new code for ${shown}.`;
  if (item.required) return `Verify this ${noun} with a code before you submit.`;
  return `Optional. If you enter ${isEmail ? 'an email address' : 'a phone number'}, verify it with a code.`;
}

interface VerificationActionProps {
  field: FieldControlProps;
  verification: ReturnType<typeof useFormVerification>;
  noteId: string;
  shown: string | null;
}

const VerificationActions = ({field, verification, noteId, shown}: VerificationActionProps) => {
  const {flow, start, pending, canSend} = verification;
  const {inputId, preview, disabled} = field;
  return (
    <>
      {pending ? (
        <CodeStep
          flow={flow}
          statusId={noteId}
          idBase={`${inputId}-verify`}
          destination={shown ?? flow.state.destination}
          previewNote={preview ? PREVIEW_NOTE : undefined}
          onCancel={flow.reset}
        />
      ) : null}
      {!pending ? (
        <div className="dynamic-form-inline-actions">
          <button
            type="button"
            className="itg-btn itg-btn-outline"
            aria-describedby={noteId}
            onClick={start}
            disabled={disabled || !canSend || flow.state.phase === 'sending'}
          >
            {flow.state.phase === 'sending' ? 'Sending…' : 'Send code'}
          </button>
          {flow.state.error ? (
            <p className="itg-error dynamic-form-inline-error" role="alert">
              {flow.state.error}
            </p>
          ) : null}
        </div>
      ) : null}
    </>
  );
};

/**
 * A typed or selected email address or phone number that must be verified with a form-scoped code (guests included). Sending is
 * always the visitor's choice: an optional question may stay blank, and requiredness alone never sends a code.
 */
export const VerifiedContactField = (props: VerifiedContactProps) => {
  const {item, value, onChange, onCodeEntry, inputId, describedBy, member, contact} = props;
  const answer = verifiedAnswer(value);
  const typed = contact?.destination ?? answer.value ?? '';
  const verification = useFormVerification({
    item, answer: {...answer, value: typed}, contactId: contact?.id, onChange,
  });
  const isEmail = item.type !== 'phone';
  const {edit, destination} = verification;
  const proven = contact ? hasContactProof(item, answer) : hasProof(answer) || previouslyVerified(answer);
  const onAccount = !proven && verifiedOnAccount(item, typed, member);
  const noteId = contact ? `${inputId}-status` : `${inputId}-verification`;
  const shown = isEmail ? destination : formatNationalInputDisplay(destination ?? '');

  const enteringCode = verification.pending && !proven && !onAccount;
  useLayoutEffect(() => {
    if (!enteringCode || !onCodeEntry) return;
    onCodeEntry(item.id, true);
    return () => onCodeEntry(item.id, false);
  }, [enteringCode, item.id, onCodeEntry]);

  return (
    <div className="dynamic-form-verified">
      {contact ? null : (
        <TextInputField
          {...props}
          value={typed}
          describedBy={joinIds(noteId, describedBy)}
          onChange={(next) => edit(typeof next === 'string' ? next : '')}
        />
      )}
      {!enteringCode ? (
        <p
          className={`itg-field-hint dynamic-form-verified-note${proven || onAccount ? ' dynamic-form-verified-note--ok' : ''}`}
          id={noteId}
        >
          {verificationNote(props, proven, onAccount, shown)}
        </p>
      ) : null}
      {!proven && !onAccount ? (
        <VerificationActions field={props} verification={verification} noteId={noteId} shown={shown} />
      ) : null}
    </div>
  );
};
