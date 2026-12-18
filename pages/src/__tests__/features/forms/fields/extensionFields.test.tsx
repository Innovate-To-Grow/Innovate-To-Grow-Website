import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, describe, expect, it} from 'vitest';
import {FIELD_EXTENSIONS, resolveExtensionField} from '@/features/forms/components/extensions/fieldExtensions';
import {resolveField} from '@/features/forms/components/fields/shell/fieldRegistry';
import {memberContext, profileQuestion, question} from '../fixtures/formFixtures';
import {QuestionHarness} from '../fixtures/QuestionHarness';

const value = () => JSON.parse(screen.getByTestId('value').textContent ?? 'null');
const verified = {mode: 'required' as const, accept_account_verified: true};
const inRouter = (ui: React.ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>);

// Outside a form instance (no extension provider): what each extension field shows and keeps local.
describe('extension fields', () => {
  afterEach(cleanup);

  it('routes account, verification and upload questions to the extension point', () => {
    expect(resolveExtensionField(profileQuestion('a', 'organization', 'organization'))).toBe(FIELD_EXTENSIONS.memberProfileValue);
    expect(resolveExtensionField(profileQuestion('b', 'phone', 'phone'))).toBe(FIELD_EXTENSIONS.memberProfileContact);
    expect(resolveExtensionField(question('c', 'email', {verification: verified}))).toBe(FIELD_EXTENSIONS.verifiedContact);
    expect(resolveExtensionField(question('d', 'file_upload'))).toBe(FIELD_EXTENSIONS.fileUpload);
    expect(resolveExtensionField(question('e', 'email'))).toBeNull();
    expect(resolveField(question('f', 'unknown' as never))).toBeNull();
  });

  it('shows an account value read-only, without an Edit button when editing is off', () => {
    inRouter(<QuestionHarness item={profileQuestion('q', 'organization', 'organization', {label: 'Org'})} member={memberContext()} />);
    const input = screen.getByLabelText('Org');
    expect(input).toHaveValue('UC Merced');
    expect(input).toHaveAttribute('readonly');
    expect(input).toHaveAccessibleDescription('Automatically filled from your account.');
    expect(screen.queryByRole('button', {name: 'Edit'})).toBeNull();
  });

  it('explains a missing account value, or a missing member', () => {
    inRouter(<QuestionHarness item={profileQuestion('q', 'job_title', 'job_title', {label: 'Title'})} member={memberContext({profile: {}})} />);
    expect(screen.getByText(/Your account does not include this information yet/)).toBeInTheDocument();
    expect(screen.queryByText('Automatically filled from your account.')).toBeNull();
    expect(screen.getByLabelText('Title')).toHaveAccessibleDescription(/Your account does not include/);
    expect(screen.getByRole('link', {name: 'your account page'})).toHaveAttribute('href', '/account');
    cleanup();
    inRouter(<QuestionHarness item={profileQuestion('q', 'job_title', 'job_title', {label: 'Title'})} />);
    expect(screen.getByText('Sign in to fill this in from your account.')).toBeInTheDocument();
  });

  it('lists every member email as a radio, preselecting the primary one; choosing changes only the answer', () => {
    inRouter(<QuestionHarness item={profileQuestion('q', 'email', 'email', {label: 'Email', required: true})} member={memberContext()} />);
    expect(screen.getByText('Choose an email address from your account.')).toBeInTheDocument();
    const primary = screen.getByRole('radio', {name: /ada@ucmerced\.edu/});
    expect(primary).toBeChecked();
    expect(primary).toHaveAccessibleDescription('Choose an email address from your account. This email address is already verified.');
    expect(screen.getByRole('radio', {name: 'ada@ucmerced.edu Primary Verified'})).toBe(primary);
    expect(screen.getByRole('radio', {name: 'ada@example.com Secondary Unverified'})).not.toBeChecked();
    expect(screen.queryByRole('radio', {name: 'None'})).toBeNull();
    fireEvent.click(screen.getByRole('radio', {name: /ada@example\.com/}));
    expect(value()).toEqual({contact_id: 'e2'});
    expect(screen.queryByText('This email address is already verified.')).toBeNull();
    // Outside a form instance nothing may change the account.
    expect(screen.queryByRole('button', {name: /Verify/})).toBeNull();
    expect(screen.queryByRole('button', {name: 'Add New Email Address'})).toBeNull();
  });

  it('lists phones without a primary badge, preselects the default one and offers None when optional', () => {
    inRouter(<QuestionHarness item={profileQuestion('q', 'phone', 'phone', {label: 'Phone'})} member={memberContext()} />);
    expect(screen.getByText('Choose a phone number from your account.')).toBeInTheDocument();
    expect(screen.getByRole('radio', {name: '(209) 555-0100 Verified'})).toBeChecked();
    expect(screen.queryByText('Primary')).toBeNull();
    expect(screen.getByText('This phone number is already verified.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', {name: 'None'}));
    expect(value()).toEqual({contact_id: null});
    cleanup();
    inRouter(<QuestionHarness item={profileQuestion('q', 'phone', 'phone', {label: 'Phone'})} member={memberContext({phones: []})} />);
    expect(screen.getByText('Your account has no phone numbers yet.')).toBeInTheDocument();
    cleanup();
    inRouter(<QuestionHarness item={profileQuestion('q', 'email', 'email', {label: 'Email'})} />);
    expect(screen.getByText('Sign in to choose from your account.')).toBeInTheDocument();
  });

  it('does not preselect a primary email the question does not accept', () => {
    const item = profileQuestion('q', 'email', 'email', {label: 'Email', config: {allowed_domains: ['example.com']}});
    inRouter(<QuestionHarness item={item} member={memberContext()} />);
    expect(value()).toEqual({contact_id: null});
    expect(screen.getByRole('radio', {name: /ada@ucmerced\.edu/})).toBeDisabled();
    expect(screen.getByText('Not accepted for this question.')).toBeInTheDocument();
    expect(screen.getByRole('radio', {name: /ada@example\.com/})).toBeEnabled();
  });

  it('keeps a typed email or phone that needs verification as the answer value', () => {
    inRouter(<QuestionHarness item={question('q', 'phone', {label: 'Mobile', verification: verified})} />);
    fireEvent.change(screen.getByLabelText('Mobile'), {target: {value: '209 555 0100'}});
    expect(value()).toEqual({value: '209 555 0100'});
  });

  it('explains that uploads need a form instance', () => {
    inRouter(<QuestionHarness item={question('q', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf'], max_files: 2}})} />);
    const input = screen.getByLabelText('Files');
    expect(input).toBeDisabled();
    expect(input).toHaveAttribute('multiple');
    expect(screen.getByText('File uploads are not available here.')).toBeInTheDocument();
  });
});
