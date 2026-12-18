import type {FormQuestionItem} from '@/features/forms/api';
import {maxLengthOf} from '../../state/model/items';
import type {FieldControlProps} from '../shell/fieldTypes';

interface InputShape {
  type: string;
  autoComplete?: string;
  inputMode?: 'text' | 'email' | 'tel' | 'url' | 'decimal' | 'numeric';
}

const SHAPES: Partial<Record<FormQuestionItem['type'], InputShape>> = {
  first_name: {type: 'text', autoComplete: 'given-name'},
  middle_name: {type: 'text', autoComplete: 'additional-name'},
  last_name: {type: 'text', autoComplete: 'family-name'},
  organization: {type: 'text', autoComplete: 'organization'},
  job_title: {type: 'text', autoComplete: 'organization-title'},
  email: {type: 'email', autoComplete: 'email', inputMode: 'email'},
  phone: {type: 'tel', autoComplete: 'tel-national', inputMode: 'tel'},
  url: {type: 'url', autoComplete: 'url', inputMode: 'url'},
  // Plain text keeps what was typed (a native number input drops invalid text, hiding the mistake).
  number: {type: 'text', inputMode: 'decimal'},
  date: {type: 'date'},
  time: {type: 'time'},
  datetime: {type: 'datetime-local'},
};

const TEMPORAL_LIMITS: Partial<Record<FormQuestionItem['type'], ['min_date' | 'min_time' | 'min_datetime', 'max_date' | 'max_time' | 'max_datetime']>> = {
  date: ['min_date', 'max_date'],
  time: ['min_time', 'max_time'],
  datetime: ['min_datetime', 'max_datetime'],
};

function limitsOf(item: FormQuestionItem): {min?: string; max?: string; maxLength?: number} {
  const temporal = TEMPORAL_LIMITS[item.type];
  if (temporal) {
    const [minKey, maxKey] = temporal;
    return {min: item.config?.[minKey] || undefined, max: item.config?.[maxKey] || undefined};
  }
  if (item.type === 'number') return {};
  return {maxLength: maxLengthOf(item)};
}

/** Single-line text, email, phone, URL, number, date, time and date-time questions, and paragraphs. */
export const TextInputField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => {
  const text = typeof value === 'string' ? value : '';
  const common = {
    id: inputId,
    className: 'itg-input dynamic-form-input',
    value: text,
    required: item.required,
    disabled,
    placeholder: item.placeholder || undefined,
    'aria-describedby': describedBy,
    'aria-invalid': invalid || undefined,
  };
  if (item.type === 'paragraph') {
    return (
      <textarea
        {...common}
        rows={5}
        maxLength={maxLengthOf(item)}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  const shape = SHAPES[item.type] ?? {type: 'text'};
  // Time inputs may report seconds; answers keep minutes ("HH:MM", "YYYY-MM-DDTHH:MM") as the server expects.
  const normalize = (raw: string) => {
    if (item.type === 'datetime') return raw.slice(0, 16);
    return item.type === 'time' ? raw.slice(0, 5) : raw;
  };
  return (
    <input
      {...common}
      {...limitsOf(item)}
      type={shape.type}
      autoComplete={shape.autoComplete}
      inputMode={shape.inputMode}
      onChange={(event) => onChange(normalize(event.target.value))}
    />
  );
};
