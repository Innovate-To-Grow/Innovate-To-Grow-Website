import {cleanup, fireEvent, render, screen, within} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {FormRenderer} from '@/features/forms/components/root/FormRenderer';
import {apiError, definition, guest, layout, question, submitResult} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({fetchFormDefinition: vi.fn(), submitFormResponse: vi.fn(), sendFormCode: vi.fn()}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
}));

const twoPages = () =>
  definition({
    items: [
      layout('s1', 'section', {label: 'About you', text: 'A few details.'}),
      question('q1', 'short_text', {label: 'Name', required: true}),
      layout('pb', 'page_break'),
      layout('h1', 'heading', {label: 'Your idea'}),
      layout('d1', 'description', {text: 'Be brief.'}),
      layout('dv', 'divider'),
      question('q2', 'paragraph', {label: 'Idea', help_text: 'One paragraph.'}),
    ],
  });

describe('FormRenderer pages', () => {
  beforeEach(() => {
    auth.current = guest;
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('splits pages at page breaks, validates before moving on and shows progress', async () => {
    api.fetchFormDefinition.mockResolvedValue(twoPages());
    api.submitFormResponse.mockResolvedValue(submitResult());
    renderForm();
    expect(await screen.findByText('Page 1 of 2')).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '1');
    expect(screen.getByRole('heading', {level: 3, name: 'About you'})).toBeInTheDocument();
    expect(screen.queryByLabelText('Idea')).toBeNull();
    fireEvent.click(screen.getByRole('button', {name: 'Next'}));
    expect(document.activeElement).toBe(screen.getByRole('group', {name: 'Please fix 1 problem:'}));
    fireEvent.change(screen.getByLabelText(/Name/), {target: {value: 'Ada'}});
    // Enter in a field on an earlier page moves on instead of submitting.
    fireEvent.submit(screen.getByLabelText(/Name/).closest('form') as HTMLFormElement);
    expect(screen.getByText('Page 2 of 2')).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole('group', {name: 'Page 2 of 2'}));
    expect(screen.getByRole('heading', {level: 4, name: 'Your idea'})).toBeInTheDocument();
    expect(screen.getByText('Be brief.')).toBeInTheDocument();
    expect(screen.getByRole('separator')).toBeInTheDocument();
    expect(screen.getByLabelText('Idea')).toHaveAccessibleDescription('One paragraph.');
    fireEvent.click(screen.getByRole('button', {name: 'Back'}));
    expect(screen.getByLabelText(/Name/)).toHaveValue('Ada');
    fireEvent.click(screen.getByRole('button', {name: 'Next'}));
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    await screen.findByText('Thanks for your feedback!');
    expect(api.submitFormResponse.mock.calls[0][1].answers).toEqual({q1: 'Ada', q2: null});
    expect(api.submitFormResponse).not.toHaveBeenCalledTimes(2);
  });

  it('keeps Next on the verification page and replaces the old warning with a code reminder', async () => {
    const form = twoPages();
    form.items[1] = question('q1', 'email', {
      label: 'Email', required: true, verification: {mode: 'required', accept_account_verified: false},
    });
    api.fetchFormDefinition.mockResolvedValue(form);
    api.sendFormCode.mockResolvedValueOnce({detail: 'sent', challenge_id: 'c1'});
    renderForm();
    const email = await screen.findByLabelText(/Email/);
    const next = screen.getByRole('button', {name: 'Next'});
    fireEvent.change(email, {target: {value: 'ada@example.com'}});
    fireEvent.click(next);
    expect(email).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('group', {name: 'Please fix 1 problem:'})).toHaveTextContent('Verify this email address');
    fireEvent.click(screen.getByRole('button', {name: 'Send code'}));
    await screen.findByLabelText('Verification code');
    expect(email).not.toHaveAttribute('aria-invalid');
    expect(screen.queryByText(/Verify this email address/)).toBeNull();
    expect(screen.queryByRole('group', {name: 'Please fix 1 problem:'})).toBeNull();
    fireEvent.click(next);
    expect(screen.getByText('Page 1 of 2')).toBeInTheDocument();
    expect(screen.getByRole('group', {name: 'Please fix 1 problem:'})).toHaveTextContent('Enter the code and select Verify.');
    expect(screen.getByLabelText('Verification code')).toBeInTheDocument();
  });

  it('hides the progress when the block turns it off', async () => {
    api.fetchFormDefinition.mockResolvedValue(twoPages());
    renderForm({showProgress: false});
    await screen.findByLabelText(/Name/);
    expect(screen.queryByText('Page 1 of 2')).toBeNull();
  });

  it('jumps back to the first page with a problem when submitting', async () => {
    api.fetchFormDefinition.mockResolvedValue(
      definition({items: [question('q1', 'short_text', {label: 'Name'}), layout('pb', 'page_break'), question('q2', 'email', {label: 'Email', required: true})]}),
    );
    api.submitFormResponse.mockRejectedValue(apiError(400, {code: 'invalid_answers', field_errors: {q1: ['Name is taken.']}}));
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Next'}));
    fireEvent.change(screen.getByLabelText(/Email/), {target: {value: 'ada@example.com'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Name is taken.')).toBeInTheDocument();
    expect(screen.getByText('Page 1 of 2')).toBeInTheDocument();
  });

  it('keeps compatible answers when the form changed before submitting', async () => {
    const before = definition({
      items: [question('q1', 'short_text', {label: 'Name'}), question('q2', 'yes_no', {label: 'Attending'})],
    });
    const after = definition({
      version: {id: 'v2', number: 2},
      items: [question('q1', 'short_text', {label: 'Name'}), question('q2', 'short_text', {label: 'Attending?'})],
    });
    api.fetchFormDefinition.mockResolvedValueOnce(before).mockResolvedValueOnce(after);
    api.submitFormResponse
      .mockRejectedValueOnce(apiError(409, {code: 'stale_version', version: {id: 'v2', number: 2}}))
      .mockResolvedValueOnce(submitResult());
    renderForm();
    fireEvent.change(await screen.findByLabelText('Name'), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('radio', {name: 'Yes'}));
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('This form was updated. Please review your answers.')).toBeInTheDocument();
    expect(screen.getByLabelText('Name')).toHaveValue('Ada');
    expect(screen.getByLabelText('Attending?')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    await screen.findByText('Thanks for your feedback!');
    expect(api.submitFormResponse.mock.calls[1][1]).toMatchObject({version_id: 'v2', answers: {q1: 'Ada', q2: null}});
  });

  it('asks for a reload when the updated form cannot be fetched', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition()).mockRejectedValueOnce(apiError(500));
    api.submitFormResponse.mockRejectedValueOnce(apiError(409, {code: 'stale_version'}));
    renderForm();
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('Reload the page to see the latest version.');
  });

  it('asks for a reload instead of looping when the refetch still returns the refused version', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition());
    api.submitFormResponse.mockRejectedValue(apiError(409, {code: 'stale_version', version: {id: 'v2', number: 2}}));
    renderForm();
    fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value: 'Ada'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('Reload the page to see the latest version.');
    expect(screen.queryByText('This form was updated. Please review your answers.')).toBeNull();
    expect(screen.getByLabelText(/Your name/)).toHaveValue('Ada');
  });

  it('keeps two instances of one form apart', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition());
    render(
      <MemoryRouter initialEntries={['/about']}>
        <FormRenderer slug="feedback" placement={{route: '/about', sortOrder: 1}} />
        <FormRenderer slug="feedback" placement={{route: '/about', sortOrder: 2}} />
      </MemoryRouter>,
    );
    const [first, second] = await screen.findAllByLabelText(/Your name/);
    expect(first.id).not.toBe(second.id);
    expect(document.getElementById('dynamic-form-feedback-1')).toContainElement(first);
    expect(document.getElementById('dynamic-form-feedback-2')).toContainElement(second);
    fireEvent.change(first, {target: {value: 'Ada'}});
    expect(second).toHaveValue('');
    fireEvent.click(within(document.getElementById('dynamic-form-feedback-2') as HTMLElement).getByRole('button', {name: 'Submit'}));
    expect(second).toHaveAttribute('aria-invalid', 'true');
    expect(first).not.toHaveAttribute('aria-invalid');
  });
});
