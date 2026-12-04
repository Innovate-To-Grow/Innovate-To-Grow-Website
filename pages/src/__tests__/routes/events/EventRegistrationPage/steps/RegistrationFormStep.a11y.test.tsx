import {cleanup, screen, waitFor} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {renderForm, submitForm} from '@/__tests__/routes/events/EventRegistrationPage/steps/registrationFormStepFixtures';

describe('RegistrationFormStep validation accessibility', () => {
  afterEach(cleanup);

  it('names the ticket group, links its error and focuses the first ticket radio', async () => {
    renderForm({}, {selectedTicketId: ''});
    submitForm();

    const group = screen.getByRole('radiogroup', {name: /Select a Ticket/});
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toBe('Please select a ticket.');
    expect(group.getAttribute('aria-describedby')).toBe(alert.id);
    await waitFor(() => expect(document.activeElement).toBe(screen.getAllByRole('radio')[0]));
  });

  it('marks an empty required name invalid and focuses it', async () => {
    renderForm({}, {attendeeLastName: ''});
    submitForm();

    const input = screen.getByLabelText(/Last Name/);
    await waitFor(() => expect(input.getAttribute('aria-invalid')).toBe('true'));
    expect(input.getAttribute('aria-describedby')).toBe(screen.getByRole('alert').id);
    await waitFor(() => expect(document.activeElement).toBe(input));
  });

  it('gives the organization input an accessible name', () => {
    renderForm({}, {attendeeOrgType: 'organization'});
    expect(screen.getByRole('textbox', {name: 'Organization name'})).toBeTruthy();
  });
});
