import {cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {apiError, definition, guest, memberDefinition, profileQuestion, question, signedIn} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({
  fetchFormDefinition: vi.fn(),
  fetchFormMemberContext: vi.fn(),
  submitFormResponse: vi.fn(),
  saveDraft: vi.fn(),
}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
}));

const draftForm = () =>
  memberDefinition({
    items: [
      profileQuestion('name', 'full_name', 'full_name', {label: 'Name'}),
      profileQuestion('email', 'email', 'email', {label: 'Email', required: true}),
      question('contact', 'email', {label: 'Contact email', verification: {mode: 'required', accept_account_verified: true}}),
      question('files', 'file_upload', {label: 'Resume', required: true, config: {max_files: 2}}),
    ],
    settings: {
      ...definition().settings, allow_save_resume: true, confirmation_type: 'redirect',
      confirmation_message: 'We received your <proposal> & notes.',
    },
  });

describe('FormRenderer preview', () => {
  beforeEach(() => {
    auth.current = signedIn();
    sessionStorage.clear();
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('renders a draft definition with synthetic account data and never writes', async () => {
    renderForm({previewMode: true, previewDefinition: draftForm()});
    expect(await screen.findByText(/Preview — responses are not recorded\. Visitors must sign in to respond\./)).toBeInTheDocument();
    expect(screen.getByLabelText('Name')).toHaveValue('Alex Example');
    expect(screen.getByRole('radio', {name: /alex@example\.edu/})).toBeChecked();
    expect(screen.getByText('Preview: verification is simulated.')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Save progress'})).toBeNull();
    const file = new File(['x'], 'resume.pdf', {type: 'application/pdf'});
    fireEvent.change(screen.getByLabelText(/Resume/), {target: {files: [file]}});
    expect(screen.getByText('resume.pdf')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Preview — nothing was submitted.')).toBeInTheDocument();
    expect(screen.getByText('We received your <proposal> & notes.')).toBeInTheDocument();
    expect(screen.queryByText('Thank you! Your response has been recorded.')).toBeNull();
    expect(screen.getByText('After submitting, visitors are taken to the page this form redirects to.')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/about');
    fireEvent.click(screen.getByRole('button', {name: 'Start over'}));
    expect(screen.getByRole('button', {name: 'Submit'})).toBeInTheDocument();
    expect(api.fetchFormDefinition).not.toHaveBeenCalled();
    expect(api.fetchFormMemberContext).not.toHaveBeenCalled();
    expect(api.submitFormResponse).not.toHaveBeenCalled();
    expect(api.saveDraft).not.toHaveBeenCalled();
    expect(sessionStorage.length).toBe(0);
  });

  it('previews a live form by slug without posting anything', async () => {
    auth.current = guest;
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    renderForm({previewMode: true});
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Preview — nothing was submitted.')).toBeInTheDocument();
    expect(screen.getByText('Confirmation message shown to respondents')).toBeInTheDocument();
    expect(screen.getByText('Thank you! Your response has been recorded.')).toBeInTheDocument();
    expect(api.submitFormResponse).not.toHaveBeenCalled();
    expect(api.fetchFormMemberContext).not.toHaveBeenCalled();
  });

  it('explains what visitors would see for an unpublished form', async () => {
    api.fetchFormDefinition.mockRejectedValue(apiError(404));
    renderForm({previewMode: true});
    expect(await screen.findByText(/Preview: this form is not published/)).toBeInTheDocument();
  });

  it('never opens an incomplete preview definition', async () => {
    renderForm({previewMode: true, previewDefinition: {title: 'Broken'} as never});
    expect(await screen.findByText('This form is no longer accepting responses.')).toBeInTheDocument();
    expect(api.fetchFormDefinition).not.toHaveBeenCalled();
  });

  it('previews a new form whose slug is not set yet', async () => {
    renderForm({slug: '', previewMode: true, previewDefinition: definition({slug: ''})});
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Preview — nothing was submitted.')).toBeInTheDocument();
    expect(api.fetchFormDefinition).not.toHaveBeenCalled();
    expect(api.submitFormResponse).not.toHaveBeenCalled();
  });

  it('shows the form, not the embed link, in an isolated admin preview', async () => {
    window.history.replaceState(null, '', '/_block-preview');
    renderForm({previewMode: true, previewDefinition: definition()});
    expect(await screen.findByLabelText(/Your name/)).toBeInTheDocument();
    window.history.replaceState(null, '', '/');
  });
});
