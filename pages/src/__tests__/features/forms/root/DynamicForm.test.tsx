import {cleanup, render, screen} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {DynamicForm} from '@/features/forms';
import {DynamicFormPage} from '@/routes/forms/DynamicFormPage';
import {definition, guest} from '../fixtures/formFixtures';

const api = vi.hoisted(() => ({fetchFormDefinition: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => guest,
}));

describe('DynamicForm', () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('loads the renderer lazily behind a local loading state', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition());
    render(
      <MemoryRouter>
        <DynamicForm slug="feedback" />
      </MemoryRouter>,
    );
    expect(screen.getByText('Loading form…')).toBeInTheDocument();
    expect(await screen.findByLabelText(/Your name/, {}, {timeout: 5000})).toBeInTheDocument();
  });

  it('renders the standalone route for the slug in the URL', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition({title: 'Apply'}));
    render(
      <MemoryRouter initialEntries={['/forms/Apply-Now']}>
        <Routes>
          <Route path="/forms/:formSlug" element={<DynamicFormPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', {level: 1, name: 'Apply'}, {timeout: 5000})).toBeInTheDocument();
    expect(api.fetchFormDefinition).toHaveBeenCalledWith('apply-now', expect.any(AbortSignal));
  });
});
