import {useParams} from 'react-router';
import {DynamicForm} from '@/features/forms';

/** `/forms/:formSlug`: a dynamic form on its own page (when the form allows a standalone page). */
export const DynamicFormPage = () => {
  const {formSlug = ''} = useParams();
  // A different form is a different instance: nothing typed into one carries over to the next.
  return <DynamicForm key={formSlug} slug={formSlug} mode="standalone" />;
};
