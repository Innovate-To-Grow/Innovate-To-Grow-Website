import {act, cleanup, fireEvent, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {apiError, definition, guest, memberContext, memberDefinition, options, question, signedIn} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({
  fetchFormDefinition: vi.fn(),
  fetchFormMemberContext: vi.fn(),
  submitFormResponse: vi.fn(),
  uploadFormFile: vi.fn(),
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

const pending = () => new Promise<never>(() => undefined);

describe('FormRenderer edge cases', () => {
  beforeEach(() => {
    auth.current = guest;
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('explains a restricted form without listed domains', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition({access: {mode: 'restricted', requires_login: true, allowed_email_domains: []}}));
    renderForm();
    expect(await screen.findByText('Only eligible members can respond to this form.')).toBeInTheDocument();
  });

  it('lists several problems and focuses the first control of a grouped question', async () => {
    api.fetchFormDefinition.mockResolvedValue(
      definition({
        items: [
          question('q1', 'checkboxes', {label: 'Topics', required: true, config: {options: options('A', 'B')}}),
          question('q2', 'short_text', {label: '', required: true}),
        ],
      }),
    );
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(screen.getByRole('group', {name: 'Please fix 2 problems:'})).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', {name: 'Topics: This question is required.'}));
    expect(document.activeElement).toBe(screen.getByRole('checkbox', {name: 'A'}));
    expect(screen.getByRole('link', {name: 'This question is required.'})).toBeInTheDocument();
  });

  it('shows the unavailable message when the form disappeared during a version change', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition()).mockRejectedValueOnce(apiError(404));
    api.submitFormResponse.mockRejectedValueOnce(apiError(409, {code: 'stale_version'}));
    renderForm();
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
  });

  it('names the questions whose files a form update cleared', async () => {
    const items = (label: string) => [question('q1', 'short_text', {label: 'Your name'}), question('f1', 'file_upload', {label})];
    api.fetchFormDefinition
      .mockResolvedValueOnce(definition({items: items('Proposal')}))
      .mockResolvedValueOnce(definition({version: {id: 'v2', number: 2}, items: items('Proposal (PDF)')}));
    api.uploadFormFile.mockResolvedValue({id: 'up1', name: 'p.pdf', size: 3, content_type: 'application/pdf'});
    api.submitFormResponse.mockRejectedValueOnce(apiError(409, {code: 'stale_version'}));
    renderForm();
    fireEvent.change(await screen.findByLabelText('Your name'), {target: {value: 'Ada'}});
    fireEvent.change(screen.getByLabelText('Proposal'), {target: {files: [new File(['abc'], 'p.pdf', {type: 'application/pdf'})]}});
    await screen.findByRole('button', {name: 'Remove p.pdf'});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    const notice = await screen.findByText(/Add them again for: Proposal \(PDF\)\./);
    expect(notice.closest('[role="status"]')).toHaveTextContent('This form was updated. Please review your answers.');
    await waitFor(() => expect(screen.queryByText('p.pdf')).toBeNull());
    expect(screen.getByLabelText('Your name')).toHaveValue('Ada');
  });

  it('keeps the loaded account context when refreshing it fails', async () => {
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    api.fetchFormMemberContext.mockResolvedValueOnce(memberContext()).mockRejectedValueOnce(apiError(500));
    api.submitFormResponse.mockRejectedValue(apiError(409, {code: 'account_value_changed'}));
    renderForm();
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('Your account information changed.');
    expect(screen.getByLabelText(/Your name/)).toHaveValue('Ada');
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(2);
  });

  it('ignores answers that arrive after the instance was removed', async () => {
    let resolveDefinition!: (value: unknown) => void;
    let rejectContext!: (error: unknown) => void;
    api.fetchFormDefinition.mockReturnValueOnce(new Promise((resolve) => (resolveDefinition = resolve)));
    renderForm();
    cleanup();
    await act(async () => resolveDefinition(definition()));
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValueOnce(memberDefinition());
    api.fetchFormMemberContext.mockReturnValueOnce(new Promise((_, reject) => (rejectContext = reject)));
    renderForm();
    await screen.findByText('Loading form…');
    await act(async () => {});
    cleanup();
    await act(async () => rejectContext(apiError(500)));
    api.fetchFormDefinition.mockReturnValueOnce(pending());
    renderForm();
    cleanup();
    expect(api.fetchFormDefinition).toHaveBeenCalledTimes(3);
  });

  it('rejects a failed definition load after removal without updating', async () => {
    let rejectDefinition!: (error: unknown) => void;
    api.fetchFormDefinition.mockReturnValueOnce(new Promise((_, reject) => (rejectDefinition = reject)));
    renderForm();
    cleanup();
    await act(async () => rejectDefinition(apiError(500)));
    expect(screen.queryByText("We couldn't load this form.")).toBeNull();
  });
});
