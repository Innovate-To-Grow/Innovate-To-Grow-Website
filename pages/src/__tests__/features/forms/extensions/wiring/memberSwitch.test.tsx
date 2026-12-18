import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {dropStepUpGrant, keepStepUpGrant, readStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {answerOf, renderExtension} from '../../fixtures/renderExtension';
import {memberContext, profileQuestion, question} from '../../fixtures/formFixtures';

const api = vi.hoisted(() => ({uploadFormFile: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));
const auth = vi.hoisted(() => ({createContactEmail: vi.fn()}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  ...auth,
}));

const files = () => question('files', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf'], max_files: 2}});

describe('another member in the same form instance', () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    dropStepUpGrant();
  });

  it("forgets the previous member's grant, cancels their uploads and ignores what arrives late", async () => {
    let finish: (value: unknown) => void = () => undefined;
    let signal: AbortSignal | null = null;
    api.uploadFormFile.mockImplementation((_slug: string, _input: unknown, _progress: unknown, abort: AbortSignal) => {
      signal = abort;
      return new Promise((resolve) => (finish = resolve));
    });
    keepStepUpGrant('member-1', 'secret', new Date(Date.now() + 600_000).toISOString());
    const view = renderExtension({item: files(), member: memberContext(), memberId: 'member-1'});
    fireEvent.change(screen.getByLabelText('Files'), {target: {files: [new File(['x'], 'a.pdf', {type: 'application/pdf'})]}});
    expect(screen.getByText('a.pdf')).toBeInTheDocument();

    view.update({memberId: 'member-2'});

    expect(readStepUpGrant('member-1')).toBeNull();
    expect(signal!.aborted).toBe(true);
    expect(screen.queryByText('a.pdf')).toBeNull();
    // The previous member's upload finishing anyway changes nothing for the next one.
    await act(async () => finish({id: 'u1', name: 'a.pdf', size: 1, content_type: 'application/pdf', expires_at: '', scan_status: 'not_scanned'}));
    expect(screen.queryByText('a.pdf')).toBeNull();
    expect(JSON.stringify(answerOf())).not.toContain('u1');
  });

  it('shows a contact created after the member context was re-read meanwhile', async () => {
    let created: (value: unknown) => void = () => undefined;
    auth.createContactEmail.mockImplementation(() => new Promise((resolve) => (created = resolve)));
    const item = profileQuestion('email', 'email', 'email', {
      label: 'Email', required: true, account: {profile_field: 'email', allow_inline_edit: true},
    });
    const view = renderExtension({item, member: memberContext()});
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Add New Email Address'})));
    fireEvent.change(screen.getByLabelText(/New email address/), {target: {value: 'new@example.com'}});
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Add & send code'})));
    // Another form on the page changed the account: this instance re-read its member context (a new object).
    view.update({member: memberContext()});
    await act(async () =>
      created({id: 'e3', email_address: 'new@example.com', email_type: 'other', subscribe: false, verified: false, created_at: ''}),
    );
    expect(screen.getByRole('radio', {name: 'new@example.com Other Unverified'})).toBeInTheDocument();
  });
});
