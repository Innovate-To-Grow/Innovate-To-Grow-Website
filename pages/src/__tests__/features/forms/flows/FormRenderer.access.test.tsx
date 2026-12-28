import {act, cleanup, fireEvent, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {
  apiError,
  definition,
  guest,
  initializing,
  memberContext,
  memberDefinition,
  profileQuestion,
  question,
  signedIn,
  submitResult,
} from '../fixtures/formFixtures';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({fetchFormDefinition: vi.fn(), fetchFormMemberContext: vi.fn(), submitFormResponse: vi.fn()}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
}));

const restricted = () =>
  definition({access: {mode: 'restricted', requires_login: true, allowed_email_domains: ['ucmerced.edu', 'uc.edu', 'x.org']}});

describe('FormRenderer access', () => {
  beforeEach(() => {
    auth.current = guest;
    sessionStorage.clear();
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('asks guests to sign in and returns them to this instance', async () => {
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    renderForm({placement: {route: '/apply', sortOrder: 3}}, '/apply?tab=1');
    const link = await screen.findByRole('link', {name: 'Sign in'});
    expect(link).toHaveAttribute('href', `/login?returnTo=${encodeURIComponent('/apply?tab=1#dynamic-form-feedback-3')}`);
    expect(screen.queryByLabelText(/Your name/)).toBeNull();
    expect(api.fetchFormMemberContext).not.toHaveBeenCalled();
  });

  it('explains which verified email domains a restricted form accepts', async () => {
    api.fetchFormDefinition.mockResolvedValue(restricted());
    renderForm();
    expect(
      await screen.findByText(
        'Only members with a verified email address ending in @ucmerced.edu, @uc.edu or @x.org can respond to this form.',
      ),
    ).toBeInTheDocument();
  });

  it('waits for the stored session before deciding', async () => {
    auth.current = initializing;
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    renderForm();
    await act(async () => {});
    expect(screen.getByText('Loading form…')).toBeInTheDocument();
  });

  it('loads the member context and pre-fills account answers', async () => {
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(
      memberDefinition({items: [profileQuestion('org', 'organization', 'organization', {label: 'Organization'})]}),
    );
    api.fetchFormMemberContext.mockResolvedValue(memberContext());
    renderForm();
    expect(await screen.findByLabelText('Organization')).toHaveValue('UC Merced');
    expect(api.fetchFormMemberContext).toHaveBeenCalledWith('feedback', expect.any(AbortSignal));
  });

  it('tells ineligible members why, and the restriction when there is no detail', async () => {
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(restricted());
    api.fetchFormMemberContext.mockResolvedValueOnce(memberContext({eligibility: {eligible: false, code: 'domain', detail: 'Use your campus email.'}}));
    renderForm();
    expect(await screen.findByText('Use your campus email.')).toBeInTheDocument();
    cleanup();
    api.fetchFormMemberContext.mockResolvedValueOnce(memberContext({eligibility: {eligible: false, code: 'domain', detail: ''}}));
    renderForm();
    expect(await screen.findByText('Your account is not eligible to respond to this form.')).toBeInTheDocument();
    expect(screen.getByText(/ending in @ucmerced.edu/)).toBeInTheDocument();
  });

  it('retries a failed member context load', async () => {
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    api.fetchFormMemberContext.mockRejectedValueOnce(apiError(500)).mockResolvedValueOnce(memberContext());
    renderForm();
    expect(await screen.findByText("We couldn't load your account information for this form.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name: 'Try again'}));
    expect(await screen.findByLabelText(/Your name/)).toBeInTheDocument();
  });

  it('tells signed-in members that public responses are not linked to them', async () => {
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(definition());
    renderForm();
    expect(await screen.findByText('Responses to this form are not linked to your account.')).toBeInTheDocument();
    expect(api.fetchFormMemberContext).not.toHaveBeenCalled();
  });

  it('keeps answers through a sign-out and resumes them when the same member signs back in', async () => {
    auth.current = signedIn('member-1');
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items: [question('q1', 'short_text', {label: 'Idea'})]}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext());
    const view = renderForm({placement: {route: '/apply', sortOrder: 0}}, '/apply');
    fireEvent.change(await screen.findByLabelText('Idea'), {target: {value: 'Solar'}});
    auth.current = guest;
    view.refresh();
    expect(screen.getByText('Your session has ended. Sign in again to submit your answers.')).toBeInTheDocument();
    expect(screen.queryByLabelText('Idea')).toBeNull();
    auth.current = signedIn('member-1');
    view.refresh();
    expect(screen.getByLabelText('Idea')).toHaveValue('Solar');
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(1);
  });

  it('starts over for a different member', async () => {
    auth.current = signedIn('member-1');
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items: [question('q1', 'short_text', {label: 'Idea'})]}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext());
    const view = renderForm();
    fireEvent.change(await screen.findByLabelText('Idea'), {target: {value: 'Solar'}});
    auth.current = signedIn('member-2');
    view.refresh();
    expect(await screen.findByLabelText('Idea')).toHaveValue('');
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(2);
  });

  it('leaves a stash it never read for the next session when sign-in state was unknown at start', async () => {
    const key = 'i2g_dynamic_form_stash:feedback:page:/apply:0';
    const stash = {formSlug: 'feedback', placementKey: 'page:/apply:0', principal: 'member-1', savedAt: Date.now(), answers: {q1: 'Solar'}};
    sessionStorage.setItem(key, JSON.stringify(stash));
    auth.current = initializing;
    api.fetchFormDefinition.mockResolvedValue(definition());
    const view = renderForm({placement: {route: '/apply', sortOrder: 0}}, '/apply');
    expect(await screen.findByLabelText(/Your name/)).toHaveValue('');
    auth.current = guest;
    view.refresh();
    await act(async () => {});
    expect(sessionStorage.getItem(key)).not.toBeNull();
    auth.current = signedIn('member-1');
    view.refresh();
    expect(await screen.findByText('Your answers were restored.')).toBeInTheDocument();
    expect(sessionStorage.getItem(key)).toBeNull();
  });

  it('asks to sign in again when the session ends during a submission, keeping the answers', async () => {
    auth.current = signedIn('member-1');
    api.fetchFormDefinition.mockResolvedValue(memberDefinition({items: [question('q1', 'short_text', {label: 'Idea'})]}));
    api.fetchFormMemberContext.mockResolvedValue(memberContext());
    api.submitFormResponse.mockRejectedValueOnce(apiError(401, {detail: 'Expired.'}));
    renderForm({placement: {route: '/apply', sortOrder: 0}}, '/apply');
    fireEvent.change(await screen.findByLabelText('Idea'), {target: {value: 'Solar'}});
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}));
    const prompt = await screen.findByText('Your session has ended. Sign in again to submit your answers.');
    expect(prompt).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', {name: 'Sign in'}));
    const stashKey = 'i2g_dynamic_form_stash:feedback:page:/apply:0';
    const stored = sessionStorage.getItem(stashKey);
    expect(stored).not.toBeNull();
    expect(JSON.parse(stored ?? '{}')).toMatchObject({principal: 'member-1', answers: {q1: 'Solar'}});
    cleanup();
    api.submitFormResponse.mockResolvedValueOnce(submitResult());
    renderForm({placement: {route: '/apply', sortOrder: 0}}, '/apply');
    expect(await screen.findByLabelText('Idea')).toHaveValue('Solar');
    expect(screen.getByText('Your answers were restored.')).toBeInTheDocument();
    await waitFor(() => expect(sessionStorage.getItem(stashKey)).toBeNull());
  });
});
