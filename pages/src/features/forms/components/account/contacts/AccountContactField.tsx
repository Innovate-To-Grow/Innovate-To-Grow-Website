import {useRef} from 'react';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import {joinIds, type FieldControlProps} from '../../fields/shell/fieldTypes';
import {useReturnFocus} from '../../verification/inlineStep';
import {AddContactPanel} from './AddContactPanel';
import {ContactOption} from './ContactOption';
import {contactRows, isEmailQuestion, selectedContactId} from './contactList';
import {ContactVerifyPanel} from './ContactVerifyPanel';
import {useContactRemoval} from './useContactVerify';

type Panel = {kind: 'none'} | {kind: 'verify'; contactId: string} | {kind: 'add'};

const NO_PANEL: Panel = {kind: 'none'};

/**
 * Choose one of the member's own email addresses (or phone numbers), verified or not. Choosing changes only this
 * answer, never the account. Unverified contacts can be verified inline, and a new one can be added, verified and
 * chosen; those two actions do change the account, and say so before anything is sent.
 */
export const AccountContactField = (props: FieldControlProps) => {
  const {item, value, onChange, inputId, describedBy, invalid, disabled, member, preview} = props;
  const {available} = useFormExtension();
  const kind = isEmailQuestion(item) ? 'email' : 'phone';
  const rows = contactRows(item, member);
  const selectedId = selectedContactId(value);
  const selected = rows.find((row) => row.id === selectedId) ?? null;
  const [panel, setPanel] = useInstanceState<Panel>(`account:panel:${item.id}`, NO_PANEL);
  const [addedHere, setAddedHere] = useInstanceState<string[]>(`account:added:${item.id}`, []);
  const [notice, setNotice] = useInstanceState<string | null>(`account:notice:${item.id}`, null);
  const removal = useContactRemoval(item.id, kind, (contactId) => {
    setAddedHere((current) => current.filter((id) => id !== contactId));
    if (panel.kind === 'verify' && panel.contactId === contactId) setPanel(NO_PANEL);
    if (selectedId === contactId) onChange({contact_id: null});
  });
  const canAct = member !== null && (available || preview) && !disabled;
  const isEmail = kind === 'email';
  const hintId = `${inputId}-account`;
  const statusId = `${inputId}-status`;
  const verifyRow = panel.kind === 'verify' ? rows.find((row) => row.id === panel.contactId) : undefined;
  const optionId = (index: number) => (index === 0 ? inputId : `${inputId}-${index}`);
  const addButton = useRef<HTMLButtonElement>(null);
  // The contact a closing panel was about (null: the Add button). Focus returns to its Verify button while it is
  // still unverified (cancelled), else to its radio button (verified, or added and chosen).
  const returnTo = useRef<string | null>(null);
  useReturnFocus(panel.kind !== 'none', () => {
    const index = returnTo.current ? rows.findIndex((row) => row.id === returnTo.current) : -1;
    if (index < 0) return addButton.current;
    return document.getElementById(`${optionId(index)}-verify`) ?? document.getElementById(optionId(index));
  });

  const open = (next: Panel) => {
    setNotice(null);
    returnTo.current = next.kind === 'verify' ? next.contactId : null;
    setPanel(next);
  };

  return (
    <div className="dynamic-form-account dynamic-form-contacts">
      <p className="itg-field-hint dynamic-form-account-note" id={hintId}>
        {isEmail ? 'Choose an email address from your account.' : 'Choose a phone number from your account.'}
      </p>
      {rows.length ? null : (
        <p className="itg-field-hint">
          {member === null
            ? 'Sign in to choose from your account.'
            : isEmail
              ? 'Your account has no email addresses yet.'
              : 'Your account has no phone numbers yet.'}
        </p>
      )}
      <div className="dynamic-form-contact-list">
        {rows.map((row, index) => (
          <ContactOption
            key={row.id}
            row={row}
            id={optionId(index)}
            name={`${inputId}-contact`}
            checked={row.id === selectedId}
            disabled={disabled}
            describedBy={joinIds(hintId, row.id === selectedId && row.verified && statusId, describedBy)}
            invalid={invalid}
            onSelect={() => onChange({contact_id: row.id})}
            onVerify={!row.verified && canAct ? () => open({kind: 'verify', contactId: row.id}) : null}
            onRemove={!row.verified && canAct && addedHere.includes(row.id) ? () => void removal.remove(row.id) : null}
            removing={removal.removingId === row.id}
          />
        ))}
        {item.required ? null : (
          <label className="dynamic-form-choice" htmlFor={`${inputId}-none`}>
            <input
              id={`${inputId}-none`}
              type="radio"
              name={`${inputId}-contact`}
              checked={selectedId === null}
              disabled={disabled}
              aria-describedby={joinIds(hintId, describedBy)}
              onChange={() => onChange({contact_id: null})}
            />
            <span>None</span>
          </label>
        )}
      </div>
      {selected?.verified ? (
        <p className="itg-field-hint dynamic-form-verified-note dynamic-form-verified-note--ok" id={statusId}>
          {isEmail ? 'This email address is already verified.' : 'This phone number is already verified.'}
        </p>
      ) : null}
      {notice ? (
        <p className="itg-field-hint dynamic-form-account-success" role="status">
          {notice}
        </p>
      ) : null}
      {removal.error ? (
        <p className="itg-error dynamic-form-inline-error" role="alert">
          {removal.error}
        </p>
      ) : null}
      {verifyRow ? (
        <ContactVerifyPanel
          itemId={item.id}
          kind={kind}
          row={verifyRow}
          idBase={`${inputId}-verify`}
          onVerified={() => {
            setPanel(NO_PANEL);
            setNotice(`${verifyRow.text} is now verified.`);
          }}
          onClose={() => setPanel(NO_PANEL)}
        />
      ) : null}
      {panel.kind === 'add' ? (
        <AddContactPanel
          item={item}
          member={member}
          idBase={`${inputId}-add`}
          onCreated={(contactId) => setAddedHere((current) => [...current, contactId])}
          onAdded={(contactId) => {
            returnTo.current = contactId;
            onChange({contact_id: contactId});
            setPanel(NO_PANEL);
            setNotice(isEmail ? 'The new email address was verified and chosen.' : 'The new phone number was verified and chosen.');
          }}
          onClose={() => setPanel(NO_PANEL)}
        />
      ) : null}
      {panel.kind !== 'add' && canAct ? (
        <div className="dynamic-form-inline-actions">
          <button type="button" className="itg-btn itg-btn-outline" ref={addButton} onClick={() => open({kind: 'add'})}>
            {isEmail ? 'Add New Email Address' : 'Add New Phone Number'}
          </button>
        </div>
      ) : null}
    </div>
  );
};
