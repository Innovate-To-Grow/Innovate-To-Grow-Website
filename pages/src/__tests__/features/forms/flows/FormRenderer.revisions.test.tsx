import {cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {
  apiError,
  definition,
  memberContext,
  memberDefinition,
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

describe('Restoring answers after a form changes', () => {
  beforeEach(() => {
    auth.current = signedIn();
  });
  afterEach(() => {
    cleanup();
    vi.resetAllMocks();
  });

  const consent = question('ok', 'consent', {label: 'Permission', required: true, config: {statement: 'Share my answers.'}});
  const file = question('docs', 'file_upload', {label: 'Docs', config: {max_files: 2, allowed_types: ['pdf'], max_file_size_mb: 1}});
  const attached = {docs: [{upload_id: 'up1', name: 'plan.pdf', size: 62, content_type: 'application/pdf'}]};
  const email = question('mail', 'email', {label: 'Email', verification: {mode: 'required', accept_account_verified: false}});
  const update = () => screen.getByRole('button', {name: 'Update response'});
  const submit = () => screen.getByRole('button', {name: 'Submit'});
  const agree = () => screen.getByRole('checkbox', {name: 'I agree'});

  async function edit(questions: typeof items, answers: object, fields: object = {}) {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({
      items: [items[0], ...questions],
      settings: settings({submission_limit_mode: 'one_per_account', allow_response_editing: true}),
    }));
    api.fetchFormMemberContext.mockResolvedValue(memberContext({existing_response: existing}));
    api.fetchOwnResponse.mockResolvedValue({
      ...existing, answers: {q1: 'old', ...answers}, version: {id: 'previous', number: 1}, ...fields,
    });
    api.updateOwnResponse.mockResolvedValue(submitResult({id: existing.id}));
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Edit your response'}));
    fireEvent.change(await screen.findByLabelText('Idea'), {target: {value: 'new'}});
  }

  it.each(['phone', 'email'] as const)('does not substitute a default %s for a cleared or deleted contact', async (kind) => {
    const contacts = ['cleared', 'missing', 'removed'].map((id) => profileQuestion(id, kind, kind));
    await edit(contacts, {cleared: {contact_id: null}, removed: {contact_id: 'deleted'}});
    fireEvent.click(update());
    expect(api.updateOwnResponse).toHaveBeenCalledWith('feedback', existing.id, {
      version_id: 'v1', answers: {q1: 'new', cleared: {contact_id: null}, missing: {contact_id: null}, removed: {contact_id: null}},
    });
  });

  it('keeps the optional attachment on an older response, even through a stale edit retry', async () => {
    await edit([file], {docs: ['up1']}, {files: attached});
    expect(await screen.findByText('plan.pdf')).toBeInTheDocument();
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({
      version: {id: 'v2', number: 2}, items: [items[0], file], settings: settings({allow_response_editing: true}),
    }));
    api.updateOwnResponse.mockRejectedValueOnce(apiError(409, {code: 'stale_version'}));
    fireEvent.click(update());
    expect(api.updateOwnResponse.mock.calls[0][2].answers.docs).toEqual(['up1']);
    await screen.findByText(/This form was updated/);
    fireEvent.click(update());
    expect(api.updateOwnResponse).toHaveBeenLastCalledWith('feedback', existing.id, {
      version_id: 'v2', answers: {q1: 'new', docs: ['up1']},
    });
  });

  it('requires consent to remove attachments when the question no longer exists', async () => {
    await edit([], {docs: ['up1']}, {files: attached});
    expect(screen.getByText('plan.pdf')).toBeVisible();
    expect(update()).toBeDisabled();
    fireEvent.submit(update().closest('form')!);
    expect(api.updateOwnResponse).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('checkbox', {name: /agree to remove/}));
    fireEvent.click(update());
    expect(api.updateOwnResponse.mock.calls[0][2].answers).toEqual({q1: 'new'});
  });

  it('can reuse a verified typed address without sending the local verification hint', async () => {
    await edit([email], {mail: 'other@example.org'}, {verified_fields: ['mail']});
    expect(screen.getByText('This email address is verified.')).toBeVisible();
    fireEvent.click(update());
    expect(api.updateOwnResponse.mock.calls[0][2].answers.mail).toEqual({value: 'other@example.org'});
  });

  it('retains server-verified values across stale edits and clears them if the server refuses verification', async () => {
    await edit([email], {mail: 'other@example.org'}, {verified_fields: ['mail']});
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({
      version: {id: 'v2', number: 2}, items: [items[0], email], settings: settings({allow_response_editing: true}),
    }));
    api.updateOwnResponse
      .mockRejectedValueOnce(apiError(409, {code: 'stale_version'}))
      .mockRejectedValueOnce(apiError(409, {code: 'verification_required', field_errors: {mail: ['Verify again.']}}));
    fireEvent.click(update());
    await screen.findByText(/This form was updated/);
    expect(screen.getByText('This email address is verified.')).toBeVisible();
    fireEvent.click(update());
    expect(await screen.findByRole('button', {name: 'Send code'})).toBeVisible();
    expect(screen.getByLabelText('Email')).toHaveValue('other@example.org');
  });

  it('requires a new code if the verified typed address changes', async () => {
    await edit([email], {mail: 'other@example.org'}, {verified_fields: ['mail']});
    fireEvent.change(screen.getByLabelText('Email'), {target: {value: 'changed@example.org'}});
    fireEvent.click(update());
    expect(api.updateOwnResponse).not.toHaveBeenCalled();
    expect(screen.getByRole('button', {name: 'Send code'})).toBeVisible();
  });

  it('checks the required middle name and links to the account when inline edits are disabled', async () => {
    const name = profileQuestion('name', 'full_name', 'full_name', {config: {show_middle: true, require_middle: true}});
    await edit([name], {});
    fireEvent.click(update());
    expect(api.updateOwnResponse).not.toHaveBeenCalled();
    expect(screen.getByText('Enter a middle name.')).toBeVisible();
    expect(screen.getByRole('link', {name: 'your account page'})).toHaveAttribute('href', '/account');
  });

  it.each(['older', undefined])('does not accept consent from draft version %s', async (version_id) => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items: [consent], settings: settings({allow_save_resume: true})}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext({draft: {answers: {ok: true}, updated_at: '', version_id}}));
    renderForm();
    expect(await screen.findByRole('checkbox', {name: 'I agree'})).not.toBeChecked();
    fireEvent.click(submit());
    expect(api.submitFormResponse).not.toHaveBeenCalled();
  });

  it('keeps same-version draft consent but requires agreement again after a stale submission', async () => {
    const first = memberDefinition({items: [consent], settings: settings({allow_save_resume: true})});
    api.fetchFormDefinition.mockResolvedValueOnce(first).mockResolvedValue({
      ...first, version: {id: 'v2', number: 2}, items: [{...consent, config: {statement: 'Publish my name.'}}],
    });
    api.fetchFormMemberContext.mockResolvedValue(memberContext({draft: {answers: {ok: true}, updated_at: '', version_id: 'v1'}}));
    api.submitFormResponse.mockRejectedValueOnce(apiError(409, {code: 'stale_version'}));
    renderForm();
    expect(await screen.findByRole('checkbox', {name: 'I agree'})).toBeChecked();
    fireEvent.click(submit());
    await screen.findByText(/This form was updated/);
    expect(agree()).not.toBeChecked();
    fireEvent.click(submit());
    expect(api.submitFormResponse).toHaveBeenCalledTimes(1);
  });

  it('never transfers a yes or a previous agreement to a new consent statement on edit', async () => {
    await edit([consent], {ok: true});
    expect(agree()).not.toBeChecked();
    fireEvent.click(update());
    expect(api.updateOwnResponse).not.toHaveBeenCalled();
  });
});
