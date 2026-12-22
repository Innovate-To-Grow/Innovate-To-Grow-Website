import {useRef} from 'react';
import {Link} from 'react-router';
import {useFormExtension} from '../../extensions/extensionContext';
import {joinIds, type FieldControlProps} from '../../fields/shell/fieldTypes';
import {useReturnFocus} from '../../verification/inlineStep';
import {previewChannels, shownValue} from './profileFields';
import {ProfileEditor} from './ProfileEditor';
import {useProfileEdit} from './useProfileEdit';

function accountHint(nameInvalid: boolean, canEdit: boolean) {
  if (!nameInvalid || canEdit) return null;
  return <> Update your name on <Link to="/account" target="_blank" rel="noopener">your account page</Link>.</>;
}

/**
 * A question answered from the member's account (name, organization, job title): the account value, read-only.
 * Where the form allows it the member may change the value here; that change is saved to the account itself after
 * a code confirms it is them (and says so before anything is saved).
 */
export const AccountValueField = ({item, onChange, inputId, describedBy, invalid, disabled, member, preview}: FieldControlProps) => {
  const {available} = useFormExtension();
  const edit = useProfileEdit(item, member, onChange);
  const shown = shownValue(item, member);
  const empty = shown === '';
  const canEdit = item.account?.allow_inline_edit === true && member !== null && (available || preview) && !disabled;
  const editing = canEdit && (edit.state.open || empty);
  const channels = preview ? previewChannels(member) : (member?.trusted_channels ?? []);
  const noteId = `${inputId}-account`;
  const editButton = useRef<HTMLButtonElement>(null);
  // The edit closed (saved or cancelled): focus returns to Edit.
  useReturnFocus(editing, () => editButton.current);
  return (
    <div className="dynamic-form-account dynamic-form-account-value">
      <input
        id={inputId}
        className="itg-input dynamic-form-input dynamic-form-account-readonly"
        type="text"
        value={shown}
        readOnly
        placeholder={empty ? 'Not in your account yet' : undefined}
        aria-describedby={joinIds((!empty || !editing) && noteId, describedBy)}
        aria-invalid={invalid || undefined}
      />
      {empty ? null : (
        <p className="itg-field-hint dynamic-form-account-note" id={noteId}>
          Automatically filled from your account.
          {accountHint(Boolean(invalid && item.type === 'full_name'), canEdit)}
        </p>
      )}
      {member ? null : <p className="itg-field-hint" id={noteId}>Sign in to fill this in from your account.</p>}
      {empty && !canEdit && member ? (
        <p className="itg-field-hint" id={noteId}>
          Your account does not include this information yet. Add it on{' '}
          <Link to="/account" target="_blank" rel="noopener">
            your account page
          </Link>
          , then come back to this form.
        </p>
      ) : null}
      {edit.state.success ? (
        <p className="itg-notice itg-notice-success dynamic-form-account-success" role="status">
          {edit.state.success}
        </p>
      ) : null}
      {editing ? (
        <ProfileEditor edit={edit} itemId={item.id} idBase={`${inputId}-edit`} channels={channels} adding={empty} disabled={disabled} />
      ) : canEdit ? (
        <div className="dynamic-form-inline-actions">
          <button type="button" className="itg-btn itg-btn-outline" ref={editButton} onClick={edit.begin}>
            Edit
          </button>
        </div>
      ) : null}
    </div>
  );
};
