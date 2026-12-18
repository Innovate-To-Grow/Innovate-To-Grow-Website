import type {FormQuestionItem} from '@/features/forms/api';
import type {FieldValue} from '../../state/model/formState';
import {optionsOf, scaleBounds} from '../../state/model/items';
import type {FieldControlProps} from '../shell/fieldTypes';

interface RadioChoice {
  value: string | number | boolean;
  label: string;
}

function choicesOf(item: FormQuestionItem): RadioChoice[] {
  if (item.type === 'yes_no') {
    return [{value: true, label: 'Yes'}, {value: false, label: 'No'}];
  }
  if (item.type === 'rating' || item.type === 'linear_scale') {
    const {min, max} = scaleBounds(item);
    return Array.from({length: Math.max(0, max - min + 1)}, (_, index) => ({
      value: min + index,
      label: String(min + index),
    }));
  }
  return optionsOf(item).map((option) => ({value: option.id, label: option.label}));
}

const isScale = (item: FormQuestionItem) => item.type === 'rating' || item.type === 'linear_scale';

/** A linear scale's end labels ("Not likely" ... "Very likely"), read with its first and last choices. */
function endLabel(index: number, count: number, minLabel?: string, maxLabel?: string) {
  const label = index === 0 ? minLabel : index === count - 1 ? maxLabel : '';
  return label ? <span className="sr-only"> ({label})</span> : null;
}

/** One answer out of several radio buttons: single choice, yes/no, rating and linear scale questions. */
export const ChoiceGroupField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => {
  const choices = choicesOf(item);
  const scale = isScale(item);
  const minLabel = item.type === 'linear_scale' ? item.config?.min_label?.trim() : '';
  const maxLabel = item.type === 'linear_scale' ? item.config?.max_label?.trim() : '';
  const selected = choices.some((choice) => choice.value === value);
  return (
    <div className={`dynamic-form-choices${scale ? ' dynamic-form-choices--scale' : ''}`}>
      {/* The end labels are read with the first and last choices (below), so they are shown only once. */}
      {minLabel ? <span className="dynamic-form-scale-label" aria-hidden="true">{minLabel}</span> : null}
      {choices.map((choice, index) => {
        const id = index === 0 ? inputId : `${inputId}-${index}`;
        return (
          <label className="dynamic-form-choice" htmlFor={id} key={String(choice.value)}>
            <input
              id={id}
              type="radio"
              name={`${inputId}-choice`}
              checked={choice.value === value}
              required={item.required}
              disabled={disabled}
              aria-describedby={describedBy}
              aria-invalid={invalid || undefined}
              onChange={() => onChange(choice.value as FieldValue)}
            />
            <span>
              {choice.label}
              {item.type === 'rating' ? <span className="sr-only"> out of {choices.length}</span> : null}
              {endLabel(index, choices.length, minLabel, maxLabel)}
            </span>
          </label>
        );
      })}
      {maxLabel ? <span className="dynamic-form-scale-label" aria-hidden="true">{maxLabel}</span> : null}
      {!item.required && selected && !disabled ? (
        <button
          type="button"
          className="itg-btn itg-btn-text dynamic-form-clear"
          onClick={() => onChange(item.type === 'single_choice' ? '' : null)}
        >
          Clear selection
        </button>
      ) : null}
    </div>
  );
};
