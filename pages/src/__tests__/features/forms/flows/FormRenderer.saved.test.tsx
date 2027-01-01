import {cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {
  apiError,
  definition,
  memberContext,
  memberDefinition,
  networkError,
  profileQuestion,
  question,
  signedIn,
  submitResult,
} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({
  fetchFormDefinition: vi.fn(),
  fetchFormMemberContext: vi.fn(),
  submitFormResponse: vi.fn(),
  sendFormCode: vi.fn(),
  verifyFormCode: vi.fn(),
  updateOwnResponse: vi.fn(),
  fetchOwnResponse: vi.fn(),
  saveDraft: vi.fn(),
  deleteDraft: vi.fn(),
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

const settings = (overrides: Partial<ReturnType<typeof definition>['settings']>) => ({...definition().settings, ...overrides});
const items = [question('q1', 'short_text', {label: 'Idea'}), question('q2', 'number', {label: 'Budget'})];
const existing = {id: 'resp-9', number: 9, submitted_at: '2026-11-02T18:00:00Z', editable_until: '2026-12-30T18:00:00Z', can_edit: true};

describe('FormRenderer saved progress and own responses', () => {
  beforeEach(() => {
    auth.current = signedIn();
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('saves progress and restores a draft that can be discarded', async () => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items, settings: settings({allow_save_resume: true})}));
    api.fetchFormMemberContext.mockResolvedValue(
      memberContext({draft: {answers: {q1: 'Solar', q2: 12.5}, updated_at: '2026-12-01T00:00:00Z'}}),
    );
    api.saveDraft.mockRejectedValueOnce(apiError(500)).mockRejectedValueOnce(networkError()).mockResolvedValueOnce({});
    api.deleteDraft.mockRejectedValueOnce(apiError(500)).mockResolvedValueOnce(undefined);
    renderForm();
    expect(await screen.findByText('Your saved progress was restored.')).toBeInTheDocument();
    expect(screen.getByLabelText('Idea')).toHaveValue('Solar');
    expect(screen.getByLabelText('Budget')).toHaveValue('12.5');
    fireEvent.click(screen.getByRole('button', {name: 'Save progress'}));
    expect(await screen.findByText("We couldn't save your progress. Please try again.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Save progress'}));
    expect(await screen.findByText(/We couldn't reach the server/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Save progress'}));
    expect(await screen.findByText('Your progress was saved.')).toBeInTheDocument();
    const saved = {version_id: 'v1', submission_key: expect.any(String), answers: {q1: 'Solar', q2: 12.5}};
    expect(api.saveDraft).toHaveBeenLastCalledWith('feedback', saved);
  });

  it('discards a restored draft', async () => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items, settings: settings({allow_save_resume: true})}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext({draft: {answers: {q1: 'Solar'}, updated_at: ''}}));
    api.deleteDraft.mockRejectedValueOnce(apiError(500)).mockResolvedValueOnce(undefined);
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Discard saved progress'}));
    expect(await screen.findByText("We couldn't discard your saved progress. Please try again.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Discard saved progress'}));
    expect(await screen.findByText('Your saved progress was discarded.')).toBeInTheDocument();
    expect(screen.getByLabelText('Idea')).toHaveValue('');
  });

  it('shows the earlier response of a one-per-account form and edits it', async () => {
    api.fetchFormDefinition.mockResolvedValue(
      memberDefinition({items, settings: settings({submission_limit_mode: 'one_per_account', allow_response_editing: true})}),
    );
    api.fetchFormMemberContext.mockResolvedValue(memberContext({existing_response: existing}));
    api.fetchOwnResponse
      .mockRejectedValueOnce(apiError(403))
      .mockResolvedValue({id: 'resp-9', number: 9, answers: {q1: 'Wind', q2: 3}, version: {id: 'v1', number: 1}, editable_until: null, can_edit: true});
    api.updateOwnResponse.mockResolvedValue(submitResult({id: 'resp-9', editable_until: '2026-12-30T18:00:00Z'}));
    renderForm();
    expect(await screen.findByText(/You have already submitted this form on November 2, 2026\./)).toBeInTheDocument();
    expect(screen.queryByLabelText('Idea')).toBeNull();
    fireEvent.click(screen.getByRole('button', {name: 'Edit your response'}));
    expect(await screen.findByText('This response can no longer be edited.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Edit your response'}));
    expect(await screen.findByText('You are editing your submitted response.')).toBeInTheDocument();
    expect(screen.getByLabelText('Idea')).toHaveValue('Wind');
    fireEvent.change(screen.getByLabelText('Idea'), {target: {value: 'Wind farm'}});
    fireEvent.click(screen.getByRole('button', {name: 'Update response'}));
    expect(await screen.findByText(/You can edit your response until/)).toBeInTheDocument();
    expect(api.updateOwnResponse).toHaveBeenCalledWith('feedback', 'resp-9', {version_id: 'v1', answers: {q1: 'Wind farm', q2: 3}});
    expect(api.submitFormResponse).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', {name: 'Submit another response'})).toBeNull();
    fireEvent.click(screen.getByRole('button', {name: 'Edit your response'}));
    expect(await screen.findByRole('button', {name: 'Update response'})).toBeInTheDocument();
  });

  it('requires a new form proof on edits and lets an expired proof be replaced without losing the selection', async () => {
    const item = profileQuestion('contact', 'email', 'email', {
      required: true, verification: {mode: 'required', accept_account_verified: false},
    });
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({
      items: [item], settings: settings({submission_limit_mode: 'one_per_account', allow_response_editing: true}),
    }));
    const member = memberContext({existing_response: existing});
    member.emails![1].verified = true;
    api.fetchFormMemberContext.mockResolvedValue(member);
    api.fetchOwnResponse.mockResolvedValue({
      ...existing, answers: {contact: {contact_id: 'e2'}}, version: {id: 'v1', number: 1},
    });
    api.sendFormCode.mockResolvedValue({detail: 'sent', challenge_id: 'challenge'});
    api.verifyFormCode
      .mockResolvedValueOnce({verified: true, challenge_id: 'challenge', verification_token: 'expired'})
      .mockResolvedValueOnce({verified: true, challenge_id: 'challenge', verification_token: 'replacement'});
    api.updateOwnResponse
      .mockRejectedValueOnce(apiError(409, {code: 'verification_required', field_errors: {contact: ['Get a new code.']}}))
      .mockResolvedValueOnce(submitResult({id: 'resp-9'}));

    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Edit your response'}));
    fireEvent.click(await screen.findByRole('button', {name: 'Update response'}));
    expect(api.updateOwnResponse).not.toHaveBeenCalled();
    for (const token of ['expired', 'replacement']) {
      fireEvent.click(await screen.findByRole('button', {name: 'Send code'}));
      fireEvent.change(await screen.findByLabelText('Verification code'), {target: {value: '123456'}});
      fireEvent.click(screen.getByRole('button', {name: 'Verify'}));
      expect(await screen.findByText('This email address is verified for this form.')).toBeInTheDocument();
      fireEvent.click(screen.getByRole('button', {name: 'Update response'}));
      expect(api.updateOwnResponse).toHaveBeenLastCalledWith('feedback', 'resp-9', {
        version_id: 'v1', answers: {contact: {contact_id: 'e2', challenge_id: 'challenge', verification_token: token}},
      });
    }
    expect(await screen.findByText('Thanks for your feedback!')).toBeInTheDocument();
  });

  it('shows the real names of the files of the response being edited', async () => {
    const files = question('q3', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf'], max_files: 3, max_file_size_mb: 1}});
    api.fetchFormDefinition.mockResolvedValue(
      memberDefinition({items: [...items, files], settings: settings({submission_limit_mode: 'one_per_account', allow_response_editing: true})}),
    );
    api.fetchFormMemberContext.mockResolvedValue(memberContext({existing_response: existing}));
    api.fetchOwnResponse.mockResolvedValue({
      ...existing,
      answers: {q1: 'Wind', q3: ['up-1', 'up-2']},
      files: {q3: [{upload_id: 'up-1', name: 'Site plan.pdf', size: 2048, content_type: 'application/pdf'}]},
      version: {id: 'v1', number: 1},
    });
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Edit your response'}));
    expect(await screen.findByText('Site plan.pdf')).toBeInTheDocument();
    expect(screen.getByText('Previously uploaded file 1')).toBeInTheDocument();
  });

  it('mentions an earlier response above the form when several are allowed', async () => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext({existing_response: {...existing, submitted_at: 'bad'}}));
    renderForm();
    expect(await screen.findByText('You submitted a response.')).toBeInTheDocument();
    expect(screen.getByLabelText('Idea')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Edit your response'})).toBeNull();
  });

  it('shows the earlier response when the server reports one (submitted in another tab)', async () => {
    api.fetchFormDefinition.mockResolvedValue(
      memberDefinition({items, settings: settings({submission_limit_mode: 'one_per_account'})}),
    );
    api.fetchFormMemberContext
      .mockResolvedValueOnce(memberContext())
      .mockResolvedValueOnce(memberContext({existing_response: {...existing, can_edit: false}}));
    api.submitFormResponse.mockRejectedValue(apiError(409, {code: 'already_submitted', response_id: 'resp-9'}));
    renderForm();
    fireEvent.change(await screen.findByLabelText('Idea'), {target: {value: 'Solar'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText(/You have already submitted this form on November 2, 2026\./)).toBeInTheDocument();
    expect(screen.queryByLabelText('Idea')).toBeNull();
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(2);
  });

  it('refreshes the account context when an account value changed', async () => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext());
    api.submitFormResponse.mockRejectedValue(apiError(409, {code: 'account_value_changed', field_errors: {zz: ['Changed.']}}));
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('Your account information changed. Please review the highlighted answers. Changed.');
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(2);
  });
});
