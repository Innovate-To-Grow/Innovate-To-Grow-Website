import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import type {FormDraft} from '@/features/forms/api';
import {apiError, definition, layout, memberContext, memberDefinition, options, question, signedIn, submitResult} from '../../fixtures/formFixtures';
import {renderForm} from '../../fixtures/renderForm';

const api = vi.hoisted(() => ({
  fetchFormDefinition: vi.fn(), fetchFormMemberContext: vi.fn(), fetchOwnResponse: vi.fn(),
  saveDraft: vi.fn(), submitFormResponse: vi.fn(), updateOwnResponse: vi.fn(),
  deleteFormUpload: vi.fn(), uploadFormFile: vi.fn(),
}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()), ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()), useAuth: () => auth.current,
}));

const questions = [
  question('title', 'short_text', {label: 'Idea'}),
  question('note', 'short_text', {label: 'Note', default: 'Default note'}),
  question('topics', 'checkboxes', {label: 'Topics', config: {options: options('Science', 'History')}, default: ['o1']}),
  question('doc', 'file_upload', {label: 'Proposal', config: {allowed_types: ['pdf'], max_files: 2, max_file_size_mb: 1}}),
  question('new', 'short_text', {label: 'New question', default: 'Starter'}),
];
const file = {upload_id: 'tmp', name: 'Proposal.pdf', size: 63, content_type: 'application/pdf'};
const answers = {title: 'Wind', note: null, topics: null, doc: ['tmp']};
const saved = {answers, version_id: 'v1', updated_at: '', files: {doc: [file]}};
const button = (name: string) => screen.getByRole('button', {name});
const editable = submitResult({form_open: true, editable_until: '2032-10-20T01:00:00Z'});

function open(draft: FormDraft | null = null) {
  api.fetchFormDefinition.mockResolvedValue(memberDefinition({
    items: questions, settings: {...definition().settings, allow_save_resume: true, allow_response_editing: true},
  }));
  api.fetchFormMemberContext.mockResolvedValue(memberContext({draft}));
  renderForm();
}

describe('member drafts, submissions and editing', () => {
  beforeEach(() => {
    auth.current = signedIn();
    api.submitFormResponse.mockResolvedValue(editable);
    api.saveDraft.mockResolvedValue(saved);
  });
  afterEach(() => {
    cleanup();
    vi.resetAllMocks();
  });

  it('restores clears and completed uploads, and keeps them unchanged on an edit to the title', async () => {
    api.fetchOwnResponse.mockResolvedValue({...editable, ...saved, can_edit: true, version: {id: 'v1', number: 1}});
    api.updateOwnResponse.mockResolvedValue(editable);
    open(saved);
    expect(await screen.findByText(file.name)).toBeVisible();
    expect(screen.getByText(/expire 24 hours after upload/)).toBeVisible();
    expect(screen.getByLabelText('Note')).toHaveValue('');
    expect(screen.getByLabelText('Science')).not.toBeChecked();
    expect(screen.getByLabelText('New question')).toHaveValue('Starter');
    fireEvent.click(button('Submit'));
    fireEvent.click(await screen.findByRole('button', {name: 'Edit your response'}));
    expect(api.submitFormResponse.mock.calls[0][1].answers).toEqual({...answers, new: 'Starter'});
    expect(await screen.findByText('Already attached to this response.')).toBeVisible();
    expect(screen.getByLabelText('Note')).toHaveValue('');
    expect(screen.getByLabelText('Science')).not.toBeChecked();
    fireEvent.change(screen.getByLabelText('Idea'), {target: {value: 'Revised'}});
    fireEvent.click(button('Update response'));
    expect(await screen.findByText('Thanks for your feedback!')).toBeVisible();
    expect(api.updateOwnResponse.mock.calls[0][2].answers).toEqual({...answers, title: 'Revised', new: 'Starter'});
    expect(api.uploadFormFile).not.toHaveBeenCalled();
  });

  it('removes a restored temporary upload on the server', async () => {
    api.deleteFormUpload.mockResolvedValue(undefined);
    open(saved);
    fireEvent.click(await screen.findByRole('button', {name: 'Remove Proposal.pdf'}));
    expect(api.deleteFormUpload).toHaveBeenCalledWith('feedback', 'tmp');
    await screen.findByText('Your saved progress was restored.');
    expect(screen.queryByText(file.name)).toBeNull();
    fireEvent.click(button('Submit'));
    expect(api.submitFormResponse.mock.calls[0][1].answers.doc).toBeNull();
  });

  it('counts restored files on other pages exactly once and frees their space on removal', async () => {
    const doc = questions[3];
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({
      items: [{...doc, id: 'first', label: 'Cover'}, layout('next', 'page_break'), doc],
      settings: {...definition().settings, allow_save_resume: true, max_total_upload_mb: 1},
    }));
    const files = {doc: [{...file, size: 1024 * 1024 - 4}]};
    api.fetchFormMemberContext.mockResolvedValue(memberContext({draft: {...saved, files}}));
    api.uploadFormFile.mockResolvedValue({id: 'other'});
    renderForm();
    const choose = (input: HTMLElement, data: string) => fireEvent.change(input, {
      target: {files: [new File([data], 'new.pdf', {type: 'application/pdf'})]},
    });
    choose(await screen.findByLabelText('Cover'), '12345');
    expect(screen.getByRole('alert')).toHaveTextContent('at most 1 MB');
    expect(api.uploadFormFile).not.toHaveBeenCalled();
    fireEvent.click(button('Next'));
    await screen.findByText(file.name);
    fireEvent.click(button('Back'));
    choose(screen.getByLabelText('Cover'), '1234');
    await screen.findByText('new.pdf');
    expect(api.uploadFormFile).toHaveBeenCalledTimes(1);
    fireEvent.click(button('Next'));
    await act(async () => fireEvent.click(button('Remove Proposal.pdf')));
    choose(screen.getByLabelText('Proposal'), '12345');
    await screen.findByText('new.pdf');
    expect(api.uploadFormFile).toHaveBeenCalledTimes(2);
  });

  it('never reports a successful save while an upload is pending or failed', async () => {
    let reject!: (reason: unknown) => void;
    api.uploadFormFile.mockReturnValueOnce(new Promise((_, fail) => { reject = fail; }));
    open();
    fireEvent.change(await screen.findByLabelText('Proposal'), {
      target: {files: [new File(['data'], 'file.pdf', {type: 'application/pdf'})]},
    });
    fireEvent.click(button('Save progress'));
    expect(screen.getByText('Wait for your files to finish uploading.')).toBeVisible();
    await act(async () => reject(apiError(400)));
    fireEvent.click(button('Save progress'));
    expect(screen.getByText(/Remove or retry the files/)).toBeVisible();
    expect(api.saveDraft).not.toHaveBeenCalled();
  });

  it.each([
    {...saved, version_id: 'old'},
    {...saved, files: undefined},
    {...saved, answers: {...answers, doc: null}, files: undefined, unavailable_file_fields: ['Proposal']},
  ])('warns about unavailable uploads and never sends unverified ids', async (draft) => {
    open(draft);
    expect(await screen.findByText(/upload them again for Proposal/)).toBeVisible();
    expect(screen.getByLabelText('Idea')).toHaveValue('Wind');
    expect(screen.queryByText(file.name)).toBeNull();
    fireEvent.click(button('Submit'));
    expect(api.submitFormResponse.mock.calls[0][1].answers.doc).toBeNull();
  });

  it('blocks button and form submits during a save, then uses the same attempt key until starting over', async () => {
    let finish!: (value: FormDraft) => void;
    api.saveDraft.mockReturnValueOnce(new Promise<FormDraft>((resolve) => { finish = resolve; }));
    open();
    fireEvent.click(await screen.findByRole('button', {name: 'Save progress'}));
    const key = api.saveDraft.mock.calls[0][1].submission_key;
    expect(key).toEqual(expect.any(String));
    fireEvent.change(screen.getByLabelText('Idea'), {target: {value: 'Final'}});
    expect(button('Submit')).toBeDisabled();
    fireEvent.submit(button('Submit').closest('form')!);
    expect(api.submitFormResponse).not.toHaveBeenCalled();
    await act(async () => finish(saved));
    fireEvent.click(button('Submit'));
    expect(api.submitFormResponse.mock.calls[0][1]).toMatchObject({submission_key: key, answers: {title: 'Final'}});
    fireEvent.click(await screen.findByRole('button', {name: 'Submit another response'}));
    fireEvent.click(button('Save progress'));
    await screen.findByText('Your progress was saved.');
    expect(api.saveDraft.mock.calls[1][1].submission_key).not.toBe(key);
  });

  it('shows a rejected late save instead of confirming it', async () => {
    api.saveDraft.mockRejectedValueOnce(apiError(409, {code: 'already_submitted'}));
    open();
    fireEvent.click(await screen.findByRole('button', {name: 'Save progress'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('This response has already been submitted.');
    expect(screen.queryByText('Your progress was saved.')).toBeNull();
  });

  it('hides both actions and the edit deadline after filling the last slot', async () => {
    api.submitFormResponse.mockResolvedValue({...editable, form_open: false});
    open();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Thanks for your feedback!')).toBeVisible();
    expect(screen.queryByText(/You can edit your response/)).toBeNull();
    expect(screen.queryByRole('button', {name: 'Edit your response'})).toBeNull();
    expect(screen.queryByRole('button', {name: 'Submit another response'})).toBeNull();
  });

  it.each([true, false])('stays on the confirmation after an edit refusal, form open = %s', async (openNow) => {
    api.fetchOwnResponse.mockResolvedValue({...editable, form_open: openNow, can_edit: false, answers});
    open();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    fireEvent.click(await screen.findByRole('button', {name: 'Edit your response'}));
    const reason = openNow ? 'This response can no longer be edited.' : 'This form is no longer accepting responses or edits.';
    expect(await screen.findByRole('alert')).toHaveTextContent(reason);
    expect(screen.getByText('Thanks for your feedback!')).toBeVisible();
    expect(screen.queryByRole('button', {name: 'Update response'})).toBeNull();
    expect(Boolean(screen.queryByRole('button', {name: 'Submit another response'}))).toBe(openNow);
    expect(screen.queryByRole('button', {name: 'Edit your response'})).toBeNull();
  });
});
