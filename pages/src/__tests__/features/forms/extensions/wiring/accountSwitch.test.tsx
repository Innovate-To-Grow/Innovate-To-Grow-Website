import {act, cleanup, fireEvent, render, screen, within} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {FormRenderer} from '@/features/forms/components/root/FormRenderer';
import {definition, guest, memberContext, memberDefinition, profileQuestion, question, signedIn} from '../../fixtures/formFixtures';
import {renderForm} from '../../fixtures/renderForm';

const api = vi.hoisted(() => ({
  fetchFormDefinition: vi.fn(),
  fetchFormMemberContext: vi.fn(),
  submitFormResponse: vi.fn(),
  sendFormCode: vi.fn(),
  verifyFormCode: vi.fn(),
  uploadFormFile: vi.fn(),
}));
const auth = vi.hoisted(() => ({
  current: {} as unknown,
  requestContactEmailVerification: vi.fn(),
  verifyContactEmailCode: vi.fn(),
}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  useAuth: () => auth.current,
  requestContactEmailVerification: auth.requestContactEmailVerification,
  verifyContactEmailCode: auth.verifyContactEmailCode,
}));

const click = async (name: string | RegExp, scope: HTMLElement = document.body) => {
  await act(async () => fireEvent.click(within(scope).getByRole('button', {name})));
};

describe('account-linked state across sign-out and other form instances', () => {
  beforeEach(() => {
    sessionStorage.clear();
    api.sendFormCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1'});
    api.verifyFormCode.mockResolvedValue({verified: true, challenge_id: 'c1', verification_token: 'tok'});
    api.uploadFormFile.mockResolvedValue({id: 'u1', name: 'a.pdf', size: 1, content_type: 'application/pdf', expires_at: '', scan_status: 'pending'});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("drops the previous visitor's proofs and uploads on sign-out and keeps the other answers", async () => {
    auth.current = signedIn('member-1');
    api.fetchFormDefinition.mockResolvedValue(
      definition({
        items: [
          question('note', 'short_text', {label: 'Note'}),
          question('contact', 'email', {label: 'Contact', verification: {mode: 'required', accept_account_verified: true}}),
          question('files', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf']}}),
        ],
      }),
    );
    const view = renderForm();
    fireEvent.change(await screen.findByLabelText('Note'), {target: {value: 'keep me'}});
    fireEvent.change(screen.getByLabelText('Contact'), {target: {value: 'ada@example.com'}});
    await click('Send code');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(screen.getByText('This email address is verified.')).toBeInTheDocument();
    await act(async () => {
      fireEvent.change(screen.getByLabelText('Files'), {target: {files: [new File(['x'], 'a.pdf', {type: 'application/pdf'})]}});
    });
    expect(screen.getByText('a.pdf')).toBeInTheDocument();

    auth.current = guest;
    await act(async () => view.refresh());

    expect(screen.getByLabelText('Note')).toHaveValue('keep me');
    expect(screen.getByLabelText('Contact')).toHaveValue('ada@example.com');
    expect(screen.queryByText('This email address is verified.')).toBeNull();
    expect(screen.getByRole('button', {name: 'Send code'})).toBeEnabled();
    expect(screen.queryByText('a.pdf')).toBeNull();
  });

  it('refreshes the account in every other form instance after an inline verification, keeping their answers', async () => {
    auth.current = signedIn('member-1');
    auth.requestContactEmailVerification.mockResolvedValue({message: 'sent'});
    auth.verifyContactEmailCode.mockResolvedValue({});
    api.fetchFormDefinition.mockResolvedValue(
      memberDefinition({
        items: [
          question('note', 'short_text', {label: 'Note'}),
          profileQuestion('email', 'email', 'email', {label: 'Email', required: true}),
        ],
      }),
    );
    let verified = false;
    api.fetchFormMemberContext.mockImplementation(async () =>
      memberContext({
        emails: [
          {id: 'e1', address: 'ada@ucmerced.edu', type: 'primary', is_primary: true, verified: true},
          {id: 'e2', address: 'ada@example.com', type: 'secondary', is_primary: false, verified},
        ],
      }),
    );
    render(
      <MemoryRouter>
        <section data-testid="first">
          <FormRenderer slug="feedback" placement={{route: '/', sortOrder: 1}} />
        </section>
        <section data-testid="second">
          <FormRenderer slug="feedback" placement={{route: '/', sortOrder: 2}} />
        </section>
      </MemoryRouter>,
    );
    const first = screen.getByTestId('first');
    const second = screen.getByTestId('second');
    fireEvent.change(await within(second).findByLabelText('Note'), {target: {value: 'typed in the second form'}});
    await within(first).findByLabelText('Note');
    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(2);

    await click('Verify ada@example.com', first);
    await click('Send code', first);
    fireEvent.change(within(first).getByLabelText('Verification code'), {target: {value: '123456'}});
    verified = true;
    await click('Verify', first);

    expect(api.fetchFormMemberContext).toHaveBeenCalledTimes(4);
    expect(within(second).getByRole('radio', {name: 'ada@example.com Secondary Verified'})).toBeInTheDocument();
    expect(within(second).getByLabelText('Note')).toHaveValue('typed in the second form');
    expect(within(first).getByRole('radio', {name: 'ada@example.com Secondary Verified'})).toBeInTheDocument();
  });
});
