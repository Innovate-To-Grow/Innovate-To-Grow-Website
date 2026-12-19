import {render} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {FormRenderer} from '@/features/forms/components/root/FormRenderer';
import type {DynamicFormProps} from '@/features/forms/components/root/formInstance';
import {LocationProbe} from './LocationProbe';

/** Renders one form instance (the lazy chunk's component, without Suspense) inside a router. */
export function renderForm(props: Partial<DynamicFormProps> = {}, path = '/about') {
  // A new element tree each time, so a re-render reaches the form (useAuth is mocked, not a context).
  const tree = () => (
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route
          path="*"
          element={
            <>
              <FormRenderer slug="feedback" {...props} />
              <LocationProbe />
            </>
          }
        />
      </Routes>
    </MemoryRouter>
  );
  const view = render(tree());
  // Re-renders the form after a test changed what useAuth returns.
  return {...view, refresh: () => view.rerender(tree())};
}
