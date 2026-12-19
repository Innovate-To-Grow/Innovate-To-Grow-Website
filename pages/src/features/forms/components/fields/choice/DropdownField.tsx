import {optionsOf} from '../../state/model/items';
import type {FieldControlProps} from '../shell/fieldTypes';

/** One answer from a drop-down list. */
export const DropdownField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => (
  <select
    id={inputId}
    className="itg-select dynamic-form-select"
    value={typeof value === 'string' ? value : ''}
    required={item.required}
    disabled={disabled}
    aria-describedby={describedBy}
    aria-invalid={invalid || undefined}
    onChange={(event) => onChange(event.target.value)}
  >
    <option value="">{item.placeholder || 'Select an option'}</option>
    {optionsOf(item).map((option) => (
      <option key={option.id} value={option.id}>
        {option.label}
      </option>
    ))}
  </select>
);
