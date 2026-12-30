import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {apiError, definition, guest, memberDefinition, signedIn} from '../fixtures/formFixtures';
import {LayoutContext} from '@/hooks/useLayout';
import {testSite} from '@/__tests__/features/layout/components/fixtures/siteFixture';
import {EmbeddedView} from '@/features/forms/components/views/EmbeddedView';
import {renderForm} from '../fixtures/renderForm';

const api = vi.hoisted(() => ({fetchFormDefinition: vi.fn(), fetchFormMemberContext: vi.fn()}));
const auth = vi.hoisted(() => ({current: {} as unknown}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
}));

describe('FormRenderer status views', () => {
  beforeEach(() => {
    auth.current = guest;
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    window.history.replaceState(null, '', '/');
  });

  it('announces when a scheduled form opens, without its questions', async () => {
    api.fetchFormDefinition.mockResolvedValue(
      definition({status: 'scheduled', opens_at: '2027-01-15T17:00:00Z', items: []}),
    );
    renderForm();
    expect(await screen.findByText(/This form opens on Friday, January 15, 2027 at 9:00 AM PST\./)).toBeInTheDocument();
    expect(screen.getByRole('heading', {level: 2, name: 'Feedback form'})).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Submit'})).toBeNull();
  });

  it('falls back to a generic scheduled message without a valid opening time', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition({status: 'scheduled', opens_at: 'soon', items: []}));
    renderForm();
    expect(await screen.findByText('This form is not open for responses yet.')).toBeInTheDocument();
  });

  it('shows the closed message, or the default one', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition({status: 'closed', closed_message: 'Applications closed.'}));
    renderForm();
    expect(await screen.findByText('Applications closed.')).toBeInTheDocument();
    cleanup();
    api.fetchFormDefinition.mockResolvedValueOnce(definition({status: 'closed', closed_message: ''}));
    renderForm();
    expect(await screen.findByText('This form is no longer accepting responses.')).toBeInTheDocument();
  });

  it('treats archived and missing forms as no longer available', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition({status: 'archived'}));
    renderForm();
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
    cleanup();
    api.fetchFormDefinition.mockRejectedValueOnce(apiError(404, {code: 'not_found'}));
    renderForm();
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
  });

  it('never fetches an invalid slug', async () => {
    renderForm({slug: '../admin'});
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
    expect(api.fetchFormDefinition).not.toHaveBeenCalled();
  });

  it('offers a retry when the definition could not be loaded', async () => {
    api.fetchFormDefinition.mockRejectedValueOnce(apiError(500)).mockResolvedValueOnce(null);
    api.fetchFormDefinition.mockResolvedValueOnce(definition());
    renderForm();
    fireEvent.click(await screen.findByRole('button', {name: 'Try again'}));
    // A malformed body is a load error too.
    fireEvent.click(await screen.findByRole('button', {name: 'Try again'}));
    expect(await screen.findByLabelText(/Your name/)).toBeInTheDocument();
    expect(api.fetchFormDefinition).toHaveBeenCalledTimes(3);
  });

  it('renders the standalone page with an h1 title and the document title', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition());
    renderForm({mode: 'standalone', showDescription: true}, '/forms/feedback');
    expect(await screen.findByRole('heading', {level: 1, name: 'Feedback form'})).toHaveClass('itg-page-title');
    expect(screen.getByText('Tell us what you think.')).toHaveClass('dynamic-form-intro');
    await waitFor(() => expect(document.title).toContain('Feedback form'));
  });

  it('refuses the standalone page of a form that is only placed on pages', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition({standalone_url: null}));
    renderForm({mode: 'standalone'}, '/forms/feedback');
    expect(await screen.findByText('This form is no longer available.')).toBeInTheDocument();
  });

  it('hides the title and description when the block asks to', async () => {
    api.fetchFormDefinition.mockResolvedValue(definition());
    renderForm({showTitle: false, showDescription: false, width: 'wide'});
    await screen.findByLabelText(/Your name/);
    expect(screen.queryByRole('heading', {name: 'Feedback form'})).toBeNull();
    expect(screen.queryByText('Tell us what you think.')).toBeNull();
    expect(document.querySelector('section.dynamic-form')).toHaveClass('dynamic-form--wide');
    expect(screen.getByRole('region', {name: 'Feedback form'})).toBeInTheDocument();
  });

  it('names the configured site in embedded form instructions without changing the destination', () => {
    render(
      <LayoutContext.Provider value={{state: 'ready', site: testSite, menus: [], footer: null, error: null}}>
        <EmbeddedView definition={definition({standalone_url: null})} />
      </LayoutContext.Provider>,
    );
    expect(screen.getByRole('link', {name: /Visit the Learning Lab website/})).toHaveAttribute(
      'href', window.location.origin + '/',
    );
  });

  it('links to the live form from a third-party frame, never rendering it there', async () => {
    window.history.replaceState(null, '', '/_embed/about');
    auth.current = signedIn();
    api.fetchFormDefinition.mockResolvedValue(memberDefinition());
    renderForm({placement: {route: '/about', sortOrder: 1}}, '/_embed/about');
    const link = await screen.findByRole('link', {name: /Open form/});
    expect(link).toHaveAttribute('href', `${window.location.origin}/forms/feedback`);
    expect(link).toHaveAttribute('target', '_blank');
    expect(screen.getByRole('heading', {name: 'Feedback form'})).toBeInTheDocument();
    expect(screen.queryByLabelText(/Your name/)).toBeNull();
    expect(api.fetchFormMemberContext).not.toHaveBeenCalled();
  });

  it('links to the site when an embedded form has no page of its own, and shows status first', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition({standalone_url: null}));
    renderForm({embedded: true});
    expect(await screen.findByRole('link', {name: /Visit the Innovate to Grow website/})).toBeInTheDocument();
    cleanup();
    api.fetchFormDefinition.mockResolvedValueOnce(definition({status: 'closed', closed_message: 'Closed now.'}));
    renderForm({embedded: true});
    expect(await screen.findByText('Closed now.')).toBeInTheDocument();
  });

  it('links an embed of a form without its own page to a first-party page that places it', async () => {
    api.fetchFormDefinition.mockResolvedValueOnce(definition({standalone_url: null, live_url: '/apply#apply-form'}));
    renderForm({embedded: true});
    const link = await screen.findByRole('link', {name: /Open form/});
    expect(link).toHaveAttribute('href', `${window.location.origin}/apply#apply-form`);
    cleanup();
    // Never an off-site address, even if one arrived.
    api.fetchFormDefinition.mockResolvedValueOnce(definition({standalone_url: null, live_url: '//evil.example/x'}));
    renderForm({embedded: true});
    expect(await screen.findByRole('link', {name: /Visit the Innovate to Grow website/})).toBeInTheDocument();
  });
});
