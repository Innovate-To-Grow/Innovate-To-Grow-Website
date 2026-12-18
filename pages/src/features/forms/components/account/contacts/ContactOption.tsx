import {Link} from 'react-router';
import {joinIds, type FieldControlProps} from '../../fields/shell/fieldTypes';
import {isEmailQuestion, selectedContactId, type ContactRow} from './contactList';
import type {useContactRemoval} from './useContactVerify';

interface ContactOptionProps {
  row: ContactRow;
  id: string;
  name: string;
  checked: boolean;
  disabled: boolean;
  describedBy: string | undefined;
  invalid: boolean;
  onSelect: () => void;
  /** Offered for every unverified contact. */
  onVerify: (() => void) | null;
  /** Offered for an unverified contact added from this form. */
  onRemove: (() => void) | null;
  removing: boolean;
}

/** One contact of the member: the address or number, its type, Primary (emails), Verified/Unverified, and actions. */
export const ContactOption = (props: ContactOptionProps) => {
  const {row, id, name, checked, disabled, describedBy, invalid, onSelect, onVerify, onRemove, removing} = props;
  return (
    <div className="dynamic-form-contact">
      <label className="dynamic-form-choice" htmlFor={id}>
        <input
          id={id}
          type="radio"
          name={name}
          checked={checked}
          disabled={disabled || (row.ineligible !== null && !checked)}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          onChange={onSelect}
        />
        <span className="dynamic-form-contact-text">
          {/* The spaces keep the parts apart in the radio's accessible name ("a@b.edu Primary Verified"). */}
          <span className="dynamic-form-contact-value">{row.text}</span>{' '}
          {row.primary ? <span className="itg-tag">Primary</span> : null}{' '}
          {row.typeLabel ? <span className="itg-tag dynamic-form-tag-plain">{row.typeLabel}</span> : null}{' '}
          <span className={`itg-tag ${row.verified ? 'itg-tag-saved' : 'dynamic-form-tag-unverified'}`}>
            {row.verified ? 'Verified' : 'Unverified'}
          </span>
          {row.ineligible ? <span className="itg-field-hint dynamic-form-contact-note"> {row.ineligible}</span> : null}
        </span>
      </label>
      {onVerify || onRemove ? (
        <span className="dynamic-form-contact-actions">
          {onVerify ? (
            <button
              type="button"
              id={`${id}-verify`}
              className="itg-btn itg-btn-outline"
              onClick={onVerify}
              disabled={disabled}
              aria-label={`Verify ${row.text}`}
            >
              Verify
            </button>
          ) : null}
          {onRemove ? (
            <button
              type="button"
              className="itg-btn itg-btn-text"
              onClick={onRemove}
              disabled={disabled || removing}
              aria-label={`Remove ${row.text} from your account`}
            >
              {removing ? 'Removing…' : 'Remove'}
            </button>
          ) : null}
        </span>
      ) : null}
    </div>
  );
};

interface ContactChoicesProps {
  field: FieldControlProps;
  rows: ContactRow[];
  optionId: (index: number) => string;
  statusId?: string;
  choose: (id: string | null) => void;
  onVerify: ((id: string) => void) | null;
  removable: string[];
  removal: ReturnType<typeof useContactRemoval>;
}

export const ContactChoices = (props: ContactChoicesProps) => {
  const {field, rows, optionId, statusId, choose, onVerify, removable, removal} = props;
  const {item, inputId, describedBy, invalid, disabled, member, value} = field;
  const selectedId = selectedContactId(value);
  const isEmail = isEmailQuestion(item);
  const hintId = `${inputId}-account`;
  return (
    <>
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
      {member && !item.account?.allow_inline_edit && !rows.some((row) => !row.ineligible) ? (
        <p className="itg-field-hint">
          Add {isEmail ? 'an eligible email address' : 'a US phone number'} on{' '}
          <Link to="/account" target="_blank" rel="noopener">your account page</Link>.
        </p>
      ) : null}
      <div className="dynamic-form-contact-list">
        {rows.map((row, index) => (
          <ContactOption
            key={row.id}
            row={row}
            id={optionId(index)}
            name={`${inputId}-contact`}
            checked={row.id === selectedId}
            disabled={disabled}
            describedBy={joinIds(hintId, row.id === selectedId && statusId, describedBy)}
            invalid={invalid}
            onSelect={() => choose(row.id)}
            onVerify={!row.verified && onVerify ? () => onVerify(row.id) : null}
            onRemove={!row.verified && removable.includes(row.id) ? () => void removal.remove(row.id) : null}
            removing={removal.removingId === row.id}
          />
        ))}
        {item.required ? null : (
          <div className="dynamic-form-contact">
            <label className="dynamic-form-choice" htmlFor={`${inputId}-none`}>
              <input
                id={`${inputId}-none`}
                type="radio"
                name={`${inputId}-contact`}
                checked={selectedId === null}
                disabled={disabled}
                aria-describedby={joinIds(hintId, describedBy)}
                onChange={() => choose(null)}
              />
              <span>None</span>
            </label>
          </div>
        )}
      </div>
    </>
  );
};
