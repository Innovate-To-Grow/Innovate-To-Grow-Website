import {act, cleanup, fireEvent, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {apiError, definition, guest, networkError, submitResult} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({fetchFormDefinition: vi.fn(), submitFormResponse: vi.fn(), fetchFormMemberContext: vi.fn()}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
}));

const deferred = <T,>() => {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return {promise, resolve, reject};
};

const fillName = async (value = 'Ada Lovelace') =>
  fireEvent.change(await screen.findByLabelText(/Your name/), {target: {value}});

describe('FormRenderer submission', () => {
  beforeEach(() => {
    auth.current = guest;
    api.fetchFormDefinition.mockResolvedValue(definition());
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  it('submits the encoded answers with the page placement and shows the confirmation', async () => {
    api.submitFormResponse.mockResolvedValue(submitResult());
    renderForm({placement: {route: '/about', sortOrder: 2}});
    await fillName('  Ada Lovelace ');
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Thanks for your feedback!')).toBeInTheDocument();
    expect(api.submitFormResponse).toHaveBeenCalledWith('feedback', {
      version_id: 'v1',
      submission_key: expect.stringMatching(/^[0-9a-f-]{36}$/),
      source: {kind: 'page', route: '/about', sort_order: 2},
      answers: {q1: 'Ada Lovelace'},
    });
    // Focus moves in an effect after the asynchronous result renders.
    await waitFor(() => expect(document.activeElement).toHaveClass('dynamic-form-confirmation'));
    fireEvent.click(screen.getByRole('button', {name: 'Submit another response'}));
    expect(screen.getByLabelText(/Your name/)).toHaveValue('');
  });

  it('shows the error summary, focuses it and links each problem to its question', async () => {
    renderForm({placement: {route: '/about', sortOrder: 0}});
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    const summary = screen.getByRole('group', {name: 'Please fix 1 problem:'});
    expect(document.activeElement).toBe(summary);
    const input = screen.getByLabelText(/Your name/);
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input.getAttribute('aria-describedby')).toContain('-q1-error');
    fireEvent.click(screen.getByRole('link', {name: 'Your name: This question is required.'}));
    expect(document.activeElement).toBe(input);
    expect(api.submitFormResponse).not.toHaveBeenCalled();
  });

  it('sends once on a double click and reuses the submission key when retrying', async () => {
    const first = deferred<never>();
    api.submitFormResponse.mockReturnValueOnce(first.promise).mockResolvedValueOnce(submitResult());
    renderForm();
    await fillName();
    const button = await screen.findByRole('button', {name: 'Submit'});
    fireEvent.click(button);
    fireEvent.click(button);
    expect(await screen.findByRole('button', {name: 'Submitting…'})).toBeDisabled();
    expect(api.submitFormResponse).toHaveBeenCalledTimes(1);
    await act(async () => first.reject(networkError()));
    expect(await screen.findByRole('alert')).toHaveTextContent("We couldn't reach the server.");
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    await screen.findByText('Thanks for your feedback!');
    const [firstCall, secondCall] = api.submitFormResponse.mock.calls;
    expect(secondCall[1].submission_key).toBe(firstCall[1].submission_key);
    expect(firstCall[1].source).toEqual({kind: 'standalone'});
  });

  it('places server field errors under their questions and keeps the others in the message', async () => {
    api.submitFormResponse.mockRejectedValue(
      apiError(400, {code: 'invalid_answers', detail: 'Invalid.', field_errors: {q1: ['Too short.'], gone: ['Old.']}}),
    );
    renderForm();
    await fillName();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Too short.')).toHaveClass('dynamic-form-error');
    expect(screen.getByRole('alert')).toHaveTextContent('Some answers need your attention. Old.');
  });

  it('shows only the field errors when every one of them has a question', async () => {
    api.submitFormResponse.mockRejectedValue(apiError(400, {code: 'invalid_answers', field_errors: {q1: ['Too short.']}}));
    renderForm();
    await fillName();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Too short.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('group', {name: 'Please fix 1 problem:'})).toBeInTheDocument();
  });

  it('refetches and shows the closed message when the form closed meanwhile', async () => {
    api.submitFormResponse.mockRejectedValue(apiError(409, {code: 'form_closed', detail: 'Closed.'}));
    renderForm();
    await fillName();
    api.fetchFormDefinition.mockResolvedValue(definition({status: 'closed', closed_message: 'See you next year.'}));
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('See you next year.')).toBeInTheDocument();
    expect(api.fetchFormDefinition).toHaveBeenLastCalledWith('feedback', undefined, {fresh: true});
  });

  it('shows the unavailable message when the form disappeared', async () => {
    api.submitFormResponse.mockRejectedValue(apiError(404, {detail: 'Not found.'}));
    renderForm();
    await fillName();
    api.fetchFormDefinition.mockRejectedValue(apiError(404));
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
  });

  it('follows a site-relative redirect with the router', async () => {
    api.submitFormResponse.mockResolvedValue(
      submitResult({confirmation: {type: 'redirect', message: '', redirect_url: '/thank-you?from=form'}}),
    );
    renderForm();
    await fillName();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/thank-you?from=form'));
  });

  it('assigns an https redirect and ignores unsafe targets', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', {...window.location, assign});
    api.submitFormResponse
      .mockResolvedValueOnce(submitResult({confirmation: {type: 'redirect', message: '', redirect_url: 'https://example.org/done'}}))
      .mockResolvedValueOnce(submitResult({confirmation: {type: 'redirect', message: 'Done.', redirect_url: 'javascript:alert(1)'}}));
    renderForm();
    await fillName();
    fireEvent.click(await screen.findByRole('button', {name: 'Submit'}));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://example.org/done'));
    fireEvent.click(await screen.findByRole('button', {name: 'Submit another response'}));
    await fillName();
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    expect(await screen.findByText('Done.')).toBeInTheDocument();
    expect(assign).toHaveBeenCalledTimes(1);
  });
});
