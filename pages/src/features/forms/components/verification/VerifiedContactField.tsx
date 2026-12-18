import {formatNationalInputDisplay} from '@/lib/format/phoneInput';
import {TextInputField} from '../fields/text/TextInputField';
import {joinIds, type FieldControlProps} from '../fields/shell/fieldTypes';
import {CodeStep} from './CodeStep';
import {hasProof, verifiedAnswer, verifiedOnAccount} from './contactMatch';
import {useFormVerification} from './useFormVerification';

const PREVIEW_NOTE = 'Preview: verification simulated. No code was sent; enter any 6 digits.';

/**
 * A typed email address or phone number that must be verified with a form-scoped code (guests included). Sending is
 * always the visitor's choice: an optional question may stay blank, and requiredness alone never sends a code.
 */
export const VerifiedContactField = (props: FieldControlProps) => {
  const {item, value, onChange, inputId, describedBy, member, preview, disabled} = props;
  const answer = verifiedAnswer(value);
  const typed = answer.value ?? '';
  const {flow, edit, start, pending, destination, canSend} = useFormVerification({item, answer, onChange});
  const isEmail = item.type !== 'phone';
  const noun = isEmail ? 'email address' : 'phone number';
  const proven = hasProof(answer);
  const onAccount = !proven && verifiedOnAccount(item, typed, member);
  const noteId = `${inputId}-verification`;
  const shown = isEmail ? destination : formatNationalInputDisplay(destination ?? '');

  let note: string;
  if (proven) note = `This ${noun} is verified.`;
  else if (onAccount) note = `This ${noun} is already verified.`;
  else if (preview) note = 'Preview: verification is simulated.';
  else if (item.required) note = `Verify this ${noun} with a code before you submit.`;
  else note = `Optional. If you enter ${isEmail ? 'an email address' : 'a phone number'}, verify it with a code.`;

  return (
    <div className="dynamic-form-verified">
      <TextInputField
        {...props}
        value={typed}
        describedBy={joinIds(noteId, describedBy)}
        onChange={(next) => edit(typeof next === 'string' ? next : '')}
      />
      <p
        className={`itg-field-hint dynamic-form-verified-note${proven || onAccount ? ' dynamic-form-verified-note--ok' : ''}`}
        id={noteId}
      >
        {note}
      </p>
      {pending ? (
        <CodeStep
          flow={flow}
          idBase={`${inputId}-verify`}
          sentText={preview ? `Preview: a code would be sent to ${shown}.` : `We sent a code to ${shown}.`}
          note={preview ? <p className="itg-field-hint dynamic-form-preview-hint">{PREVIEW_NOTE}</p> : null}
          onCancel={flow.reset}
        />
      ) : null}
      {!pending && !proven && !onAccount ? (
        <div className="dynamic-form-inline-actions">
          <button
            type="button"
            className="itg-btn itg-btn-outline"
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
    </div>
  );
};
