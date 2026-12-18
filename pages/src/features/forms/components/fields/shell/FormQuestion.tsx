import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import type {FieldValue} from '../../state/model/formState';
import {resolveField} from './fieldRegistry';
import {joinIds, questionIds, type FieldControlProps} from './fieldTypes';
import './fields.css';
import './questionLayout.css';

interface FormQuestionProps {
  item: FormQuestionItem;
  value: FieldValue;
  errors: string[] | undefined;
  /** This form instance's id prefix: every DOM id below starts with it. */
  prefix: string;
  onChange: (id: string, value: FieldValue) => void;
  onCodeEntry?: FieldControlProps['onCodeEntry'];
  disabled: boolean;
  member: FormMemberContext | null;
  preview: boolean;
}

/** One question: its label (or legend for a group of controls), help text, control and error message. */
export const FormQuestion = ({item, value, errors, prefix, onChange, onCodeEntry, disabled, member, preview}: FormQuestionProps) => {
  const entry = resolveField(item);
  if (!entry) return null;
  const ids = questionIds(prefix, item.id);
  const help = item.help_text?.trim();
  const messages = errors ?? [];
  const invalid = messages.length > 0;
  const describedBy = joinIds(help && ids.help, invalid && ids.error);
  const Control = entry.component;
  const className = `dynamic-form-question${invalid ? ' dynamic-form-question--error' : ''}`;
  const title = (
    <>
      {item.label}
      {item.required ? (
        <>
          <span className="dynamic-form-required" aria-hidden="true"> *</span>
          {entry.group ? <span className="sr-only"> (required)</span> : null}
        </>
      ) : null}
    </>
  );
  const body = (
    <>
      {help ? (
        <p className="itg-field-hint dynamic-form-help" id={ids.help}>
          {help}
        </p>
      ) : null}
      <Control
        item={item}
        value={value}
        onChange={(next) => onChange(item.id, next)}
        onCodeEntry={onCodeEntry}
        inputId={ids.input}
        describedBy={describedBy}
        invalid={invalid}
        disabled={disabled}
        member={member}
        preview={preview}
      />
      {invalid ? (
        <p className="itg-error dynamic-form-error" id={ids.error}>
          {messages.join(' ')}
        </p>
      ) : null}
    </>
  );
  if (entry.group) {
    return (
      <fieldset id={ids.field} className={className} aria-describedby={describedBy}>
        <legend className="itg-label dynamic-form-legend" id={ids.label}>
          {title}
        </legend>
        {body}
      </fieldset>
    );
  }
  return (
    <div id={ids.field} className={`itg-field ${className}`}>
      <label className="itg-label" htmlFor={ids.input} id={ids.label}>
        {title}
      </label>
      {body}
    </div>
  );
};
