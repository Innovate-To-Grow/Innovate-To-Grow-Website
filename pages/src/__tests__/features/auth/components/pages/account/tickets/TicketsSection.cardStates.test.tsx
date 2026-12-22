import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import type {EventRegistrationSummary, Registration} from '@/features/events/api';
import {TicketsSection} from '@/features/auth/components/pages/account/tickets/TicketsSection';
import {openEvent, registration} from '@/__tests__/features/auth/components/pages/account/tickets/ticketsSectionFixtures';

const renderSection = ({
  tickets = [],
  openEvents = [],
  resendingId = null,
  onResendTicketEmail = vi.fn(),
}: {
  tickets?: Registration[];
  openEvents?: EventRegistrationSummary[];
  resendingId?: string | null;
  onResendTicketEmail?: (id: string) => void;
}) =>
  render(
    <MemoryRouter>
      <TicketsSection
        tickets={tickets}
        openEvents={openEvents}
        ticketsLoading={false}
        registrationEventsLoading={false}
        resendingId={resendingId}
        onResendTicketEmail={onResendTicketEmail}
      />
    </MemoryRouter>,
  );

describe('TicketsSection card states', () => {
  beforeEach(() => {
    vi.useFakeTimers({toFake: ['Date']});
    vi.setSystemTime(new Date(2026, 3, 15, 12));
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('shows when the ticket email was sent', () => {
    const sentAt = '2026-04-10T08:30:00Z';
    renderSection({tickets: [registration({ticket_email_sent_at: sentAt, ticket_email_error: 'stale error'})]});

    expect(screen.getByText(`Email sent ${new Date(sentAt).toLocaleString()}`)).toBeInTheDocument();
    expect(screen.queryByText(/Email failed/)).not.toBeInTheDocument();
  });

  it('shows why the ticket email failed', () => {
    renderSection({tickets: [registration({ticket_email_error: 'Mailbox unavailable'})]});

    expect(screen.getByText('Email failed: Mailbox unavailable')).toBeInTheDocument();
  });

  it('disables only the ticket whose email is being resent', () => {
    const onResendTicketEmail = vi.fn();
    renderSection({
      tickets: [
        registration(),
        registration({
          id: 'registration-2',
          event: {...registration().event, id: 'event-summer', name: 'Summer Showcase'},
        }),
      ],
      resendingId: 'registration-1',
      onResendTicketEmail,
    });

    expect(screen.getByRole('button', {name: 'Sending...'})).toBeDisabled();
    const resend = screen.getByRole('button', {name: 'Resend Ticket Email'});
    expect(resend).toBeEnabled();
    fireEvent.click(resend);
    expect(onResendTicketEmail).toHaveBeenCalledWith('registration-2');
  });

  it('closes the full-screen barcode with Escape and ignores other keys', () => {
    renderSection({tickets: [registration()]});

    fireEvent.click(screen.getByRole('button', {name: 'Show the ticket barcode full screen'}));
    const dialog = screen.getByRole('dialog', {name: 'Ticket barcode'});
    expect(screen.getByRole('button', {name: 'Close'})).toHaveFocus();

    fireEvent.keyDown(document, {key: 'Enter'});
    expect(dialog).toBeInTheDocument();

    fireEvent.keyDown(document, {key: 'Escape'});
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows a dash for an open event without a location and hides a description that repeats it', () => {
    renderSection({
      openEvents: [
        // The card guards against a payload that sends null for these optional texts.
        openEvent({location: null as unknown as string, description: null as unknown as string}),
        openEvent({id: 'event-winter', name: 'Winter Showcase', location: ' Hall A ', description: 'Hall A'}),
      ],
    });

    expect(screen.getByText('—')).toBeInTheDocument();
    expect(screen.getByText('Hall A')).toBeInTheDocument();
    expect(screen.getAllByText('Hall A')).toHaveLength(1);
    expect(screen.queryByText('Fall event')).not.toBeInTheDocument();
  });
});
