import {useState} from 'react';
import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import {FormQuestion} from '@/features/forms/components/fields/shell/FormQuestion';
import {initialAnswers} from '@/features/forms/components/state/model/answers';
import type {FieldValue} from '@/features/forms/components/state/model/formState';

interface HarnessProps {
  item: FormQuestionItem;
  member?: FormMemberContext | null;
  preview?: boolean;
  errors?: string[];
  disabled?: boolean;
}

/** One question with its own state; the current value is printed as JSON for assertions. */
export const QuestionHarness = ({item, member = null, preview = false, errors, disabled = false}: HarnessProps) => {
  const [value, setValue] = useState<FieldValue>(() => initialAnswers([item], member)[item.id] ?? null);
  return (
    <>
      <FormQuestion
        item={item}
        value={value}
        errors={errors}
        prefix="t"
        onChange={(_, next) => setValue(next)}
        disabled={disabled}
        member={member}
        preview={preview}
      />
      <output data-testid="value">{JSON.stringify(value)}</output>
    </>
  );
};
