import type {FullNameAnswer} from '@/features/forms/api';
import type {FieldControlProps} from '../shell/fieldTypes';

const PARTS = [
  {key: 'first', label: 'First name', autoComplete: 'given-name', maxLength: 150},
  {key: 'middle', label: 'Middle name', autoComplete: 'additional-name', maxLength: 255},
  {key: 'last', label: 'Last name', autoComplete: 'family-name', maxLength: 150},
] as const;

const asName = (value: unknown): FullNameAnswer => {
  const name = (value && typeof value === 'object' ? value : {}) as Partial<FullNameAnswer>;
  return {first: name.first ?? '', middle: name.middle ?? '', last: name.last ?? ''};
};

/** A structured name: first, optional middle, and last, each with its own label. */
export const FullNameField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => {
  const name = asName(value);
  const showMiddle = item.config?.show_middle !== false;
  const middleRequired = showMiddle && Boolean(item.config?.require_middle);
  return (
    <div className="dynamic-form-name">
      {PARTS.filter((part) => part.key !== 'middle' || showMiddle).map((part) => {
        const id = part.key === 'first' ? inputId : `${inputId}-${part.key}`;
        const required = part.key === 'middle' ? middleRequired && item.required : item.required;
        return (
          <div className="itg-field dynamic-form-name-part" key={part.key}>
            <label className="itg-label" htmlFor={id}>
              {part.label}
              {part.key === 'middle' && !required ? ' (optional)' : ''}
            </label>
            <input
              id={id}
              className="itg-input dynamic-form-input"
              type="text"
              value={name[part.key]}
              autoComplete={part.autoComplete}
              maxLength={part.maxLength}
              required={required}
              disabled={disabled}
              aria-describedby={describedBy}
              aria-invalid={invalid || undefined}
              onChange={(event) => onChange({...name, [part.key]: event.target.value})}
            />
          </div>
        );
      })}
    </div>
  );
};
