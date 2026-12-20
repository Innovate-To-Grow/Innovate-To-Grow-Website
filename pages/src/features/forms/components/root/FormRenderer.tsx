import './forms.css';
import {FormFrame} from './FormFrame';
import {FormViewBody} from './FormViewBody';
import type {DynamicFormProps} from './formInstance';
import {useFormInstance} from './useFormInstance';

/** One dynamic form instance: loads its definition, applies status and access rules, then runs the form. */
export const FormRenderer = (props: DynamicFormProps) => {
  const instance = useFormInstance(props);
  const {options, definition} = instance;
  return (
    <FormFrame
      anchor={instance.anchor}
      width={options.width}
      title={definition?.title ?? ''}
      description={definition?.description ?? ''}
      showTitle={options.showTitle}
      showDescription={options.showDescription}
      standalone={options.mode === 'standalone'}
    >
      <FormViewBody instance={instance} />
    </FormFrame>
  );
};
