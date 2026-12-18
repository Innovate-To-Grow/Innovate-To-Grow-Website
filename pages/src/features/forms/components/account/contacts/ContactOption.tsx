import type {ContactRow} from './contactList';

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
