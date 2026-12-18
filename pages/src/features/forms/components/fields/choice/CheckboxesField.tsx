import type {FormQuestionItem} from '@/features/forms/api';
import {optionsOf} from '../../state/model/items';
import {joinIds, type FieldControlProps} from '../shell/fieldTypes';

const positive = (value: unknown): number => (typeof value === 'number' && value > 0 ? value : 0);
const options = (count: number) => (count === 1 ? 'option' : 'options');

/** The question's selection limits in words, shown before any answer, or null when it has none. */
function selectionHint(item: FormQuestionItem): string | null {
  const min = positive(item.config?.min_selections);
  const max = positive(item.config?.max_selections);
  if (min && max) return min === max ? `Select ${min} ${options(min)}.` : `Select ${min} to ${max} options.`;
  if (min) return `Select at least ${min} ${options(min)}.`;
  if (max) return `Select up to ${max} ${options(max)}.`;
  return null;
}

/** Any number of answers out of several checkboxes, within the question's selection limits. */
export const CheckboxesField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => {
  const selected = Array.isArray(value) ? value : [];
  const hint = selectionHint(item);
  const hintId = `${inputId}-limits`;
  const toggle = (id: string, checked: boolean) => {
    const next = checked ? [...selected.filter((existing) => existing !== id), id] : selected.filter((existing) => existing !== id);
    onChange(optionsOf(item).map((option) => option.id).filter((optionId) => next.includes(optionId)));
  };
  return (
    <>
      {hint ? (
        <p className="itg-field-hint dynamic-form-help" id={hintId}>
          {hint}
        </p>
      ) : null}
      <div className="dynamic-form-choices">
        {optionsOf(item).map((option, index) => {
          const id = index === 0 ? inputId : `${inputId}-${index}`;
          return (
            <label className="dynamic-form-choice" htmlFor={id} key={option.id}>
              <input
                id={id}
                type="checkbox"
                checked={selected.includes(option.id)}
                disabled={disabled}
                aria-describedby={joinIds(hint && hintId, describedBy)}
                aria-invalid={invalid || undefined}
                onChange={(event) => toggle(option.id, event.target.checked)}
              />
              <span>{option.label}</span>
            </label>
          );
        })}
      </div>
    </>
  );
};
