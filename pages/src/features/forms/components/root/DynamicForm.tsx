import {lazy, Suspense} from 'react';
import {LoadingIndicator} from '@/components/LoadingIndicator';
import type {DynamicFormProps} from './formInstance';

// Lazy boundary: the renderer, its fields and their CSS form their own chunk, so pages without a form
// (and the entry bundle every page loads) never carry them.
const FormRenderer = lazy(() => import('./FormRenderer').then((module) => ({default: module.FormRenderer})));

/** A dynamic form (CMS > Dynamic Forms) rendered natively: loads its implementation on first use. */
export const DynamicForm = (props: DynamicFormProps) => (
  <Suspense
    fallback={
      <div className="dynamic-form-loading" role="status">
        <LoadingIndicator label="Loading form…" />
      </div>
    }
  >
    <FormRenderer {...props} />
  </Suspense>
);
