import {useRef} from 'react';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import type {FieldControlProps} from '../../fields/shell/fieldTypes';
import {needsFreshContactProof} from '../../state/model/items';
import {useReturnFocus} from '../../verification/inlineStep';
import {VerifiedContactField} from '../../verification/VerifiedContactField';
import {AddContactPanel} from './AddContactPanel';
import {ContactChoices} from './ContactOption';
import {contactRows, isEmailQuestion, selectedContactId, type ContactRow} from './contactList';
import {ContactVerifyPanel} from './ContactVerifyPanel';
import {useContactRemoval} from './useContactVerify';

type Panel = {kind: 'none'} | {kind: 'verify'; contactId: string} | {kind: 'add'};

const NO_PANEL: Panel = {kind: 'none'};

interface ContactStatusProps {
  field: FieldControlProps;
  selected: ContactRow;
}

const ContactStatus = ({field, selected}: ContactStatusProps) => {
  const {item, inputId} = field;
  const noun = isEmailQuestion(item) ? 'email address' : 'phone number';
  if (needsFreshContactProof(item)) {
    if (selected.verified) return <VerifiedContactField {...field} contact={selected} />;
    return (
      <p id={`${inputId}-status`} className="itg-field-hint">
        Verify this {noun} on your account first. This form will then ask for a separate code.
      </p>
    );
  }
  return (
    <p id={`${inputId}-status`} className="itg-field-hint dynamic-form-verified-note dynamic-form-verified-note--ok">
      This {noun} is already verified.
    </p>
  );
};

function contactActions(field: FieldControlProps, rows: ContactRow[], panel: Panel, available: boolean) {
  const {item, member, disabled, preview} = field;
  const canVerify = member !== null && (available || preview) && !disabled;
  const editable = item.account?.allow_inline_edit === true;
  const adding = panel.kind === 'add' && editable;
  const verifyRow = panel.kind === 'verify' ? rows.find((row) => row.id === panel.contactId && !row.verified) : undefined;
  return {canVerify, canEdit: canVerify && editable, adding, verifyRow, panelOpen: Boolean(adding || verifyRow)};
}

function showStatus(item: FieldControlProps['item'], selected: ContactRow | null, panelOpen: boolean): selected is ContactRow {
  return !panelOpen && selected !== null && !selected.ineligible
    && (selected.verified || needsFreshContactProof(item));
}

/**
 * Choose one of the member's own email addresses (or phone numbers), verified or not. Choosing changes only this
 * answer, never the account. Unverified contacts can be verified inline, and a new one can be added, verified and
 * chosen; those two actions do change the account, and say so before anything is sent.
 */
export const AccountContactField = (props: FieldControlProps) => {
  const {item, value, onChange, inputId, member} = props;
  const {available} = useFormExtension();
  const kind = isEmailQuestion(item) ? 'email' : 'phone';
  const rows = contactRows(item, member);
  const selectedId = selectedContactId(value);
  const selected = rows.find((row) => row.id === selectedId) ?? null;
  const [panel, setPanel] = useInstanceState<Panel>(`account:panel:${item.id}`, NO_PANEL);
  const [addedHere, setAddedHere] = useInstanceState<string[]>(`account:added:${item.id}`, []);
  const [notice, setNotice] = useInstanceState<string | null>(`account:notice:${item.id}`, null);
  const {canVerify, canEdit, adding, verifyRow, panelOpen} = contactActions(props, rows, panel, available);
  const removal = useContactRemoval(item.id, kind, (contactId) => {
    setAddedHere((current) => current.filter((id) => id !== contactId));
    if (panel.kind === 'verify' && panel.contactId === contactId) setPanel(NO_PANEL);
    if (selectedId === contactId) onChange({contact_id: null});
  });
  const isEmail = kind === 'email';
  const showContactStatus = showStatus(item, selected, panelOpen);
  const optionId = (index: number) => (index === 0 ? inputId : `${inputId}-${index}`);
  const addButton = useRef<HTMLButtonElement>(null);
  // The contact a closing panel was about (null: the Add button). Focus returns to its Verify button while it is
  // still unverified (cancelled), else to its radio button (verified, or added and chosen).
  const returnTo = useRef<string | null>(null);
  useReturnFocus(panelOpen, () => {
    const index = returnTo.current ? rows.findIndex((row) => row.id === returnTo.current) : -1;
    if (index < 0) return addButton.current;
    const id = optionId(index);
    return document.getElementById(`${id}-verify`) ?? document.getElementById(id);
  });

  const open = (next: Panel) => {
    setNotice(null);
    returnTo.current = next.kind === 'verify' ? next.contactId : null;
    setPanel(next);
  };

  return (
    <div className="dynamic-form-account dynamic-form-contacts">
      <ContactChoices
        field={props}
        rows={rows}
        optionId={optionId}
        statusId={showContactStatus ? `${inputId}-status` : undefined}
        choose={(id) => {
          setNotice(null);
          onChange({contact_id: id});
        }}
        onVerify={canVerify ? (contactId) => open({kind: 'verify', contactId}) : null}
        removable={canEdit ? addedHere : []}
        removal={removal}
      />
      {showContactStatus ? <ContactStatus field={props} selected={selected} /> : null}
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
      {adding ? (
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
      {!adding && canEdit ? (
        <div className="dynamic-form-inline-actions">
          <button type="button" className="itg-btn itg-btn-outline" ref={addButton} onClick={() => open({kind: 'add'})}>
            {isEmail ? 'Add New Email Address' : 'Add New Phone Number'}
          </button>
        </div>
      ) : null}
    </div>
  );
};
