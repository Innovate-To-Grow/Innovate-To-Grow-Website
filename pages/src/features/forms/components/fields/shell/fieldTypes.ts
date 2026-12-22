import type {ComponentType} from 'react';
import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import type {FieldValue} from '../../state/model/formState';

/** What every question control receives from the shell around it. */
export interface FieldControlProps {
  item: FormQuestionItem;
  value: FieldValue;
  onChange: (value: FieldValue) => void;
  /** Only controls how the page displays validation while a form code is being entered. */
  onCodeEntry?: (id: string, open: boolean) => void;
  /** Id of the control the question's label points at (the first control of a group). */
  inputId: string;
  /** Ids of the help text and error message, for aria-describedby. */
  describedBy: string | undefined;
  invalid: boolean;
  disabled: boolean;
  /** The signed-in member's private context (synthetic in previews), or null. */
  member: FormMemberContext | null;
  preview: boolean;
}

export interface FieldEntry {
  component: ComponentType<FieldControlProps>;
  /** Several controls under one question: rendered as a fieldset with a legend instead of a label. */
  group: boolean;
}

/** DOM ids of one question in one form instance. */
export interface QuestionIds {
  input: string;
  label: string;
  help: string;
  error: string;
  field: string;
}

export function questionIds(prefix: string, itemId: string): QuestionIds {
  const base = `${prefix}-${itemId}`;
  return {input: base, label: `${base}-label`, help: `${base}-help`, error: `${base}-error`, field: `${base}-field`};
}

/** Space-separated ids, or undefined when there are none (so no empty aria attribute is rendered). */
export function joinIds(...ids: Array<string | false | null | undefined>): string | undefined {
  const present = ids.filter((id): id is string => Boolean(id));
  return present.length ? present.join(' ') : undefined;
}
