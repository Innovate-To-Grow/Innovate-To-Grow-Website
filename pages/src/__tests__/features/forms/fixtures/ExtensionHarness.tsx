import {useState} from 'react';
import {MemoryRouter} from 'react-router';
import type {FormMemberContext, FormQuestionItem, OwnResponse} from '@/features/forms/api';
import {FormExtensionProvider} from '@/features/forms/components/extensions/FormExtensionProvider';
import {FormQuestion} from '@/features/forms/components/fields/shell/FormQuestion';
import {initialAnswers} from '@/features/forms/components/state/model/answers';
import type {FieldValue} from '@/features/forms/components/state/model/formState';
import {validateQuestion} from '@/features/forms/components/state/rules/validate';
import {FileAnswersContext} from '@/features/forms/components/uploads/uploadEntries';

export interface ExtensionSetup {
  item: FormQuestionItem;
  member?: FormMemberContext | null;
  memberId?: string | null;
  preview?: boolean;
  disabled?: boolean;
  maxTotalUploadMb?: number;
  reloadMember?: () => unknown;
  instanceId?: string;
  /** The answer to start with (default: the question's initial value). */
  value?: FieldValue;
  attachedFiles?: OwnResponse['files'];
}

/** One question of a form instance with the E2 provider around it; prints the answer and its validation error. */
const Question = ({setup, member}: {setup: ExtensionSetup; member: FormMemberContext | null}) => {
  const {item, preview = false, disabled = false} = setup;
  const [value, setValue] = useState<FieldValue>(() =>
    setup.value === undefined ? (initialAnswers([item], member)[item.id] ?? null) : setup.value,
  );
  return (
    <FileAnswersContext.Provider value={{answers: {[item.id]: value}, attachedFiles: setup.attachedFiles}}>
      <FormQuestion
        item={item}
        value={value}
        errors={undefined}
        prefix={setup.instanceId ?? 't'}
        onChange={(_, next) => setValue(next)}
        disabled={disabled}
        member={member}
        preview={preview}
      />
      <output data-testid="value">{JSON.stringify(value)}</output>
      <output data-testid="error">{validateQuestion(item, value, member) ?? ''}</output>
    </FileAnswersContext.Provider>
  );
};

export const ExtensionHarness = ({setup}: {setup: ExtensionSetup}) => {
  const member = setup.member ?? null;
  return (
    <MemoryRouter>
      <FormExtensionProvider
        slug="feedback"
        versionId="v1"
        preview={setup.preview ?? false}
        instanceId={setup.instanceId ?? 't'}
        memberId={setup.memberId === undefined ? (member ? 'member-1' : null) : setup.memberId}
        maxTotalUploadMb={setup.maxTotalUploadMb ?? 10}
        member={member}
        reloadMember={setup.reloadMember ?? (() => undefined)}
      >
        {(shown) => <Question setup={setup} member={shown} />}
      </FormExtensionProvider>
    </MemoryRouter>
  );
};
