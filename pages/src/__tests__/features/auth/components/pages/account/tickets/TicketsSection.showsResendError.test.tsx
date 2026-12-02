import {cleanup, render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {TicketsSection} from '@/features/auth/components/pages/account/tickets/TicketsSection';
import {registration} from '@/__tests__/features/auth/components/pages/account/tickets/ticketsSectionFixtures';

describe('TicketsSection resend failure', () => {
  beforeEach(() => {
    vi.useFakeTimers({toFake: ['Date']});
    vi.setSystemTime(new Date(2026, 3, 15, 12));
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('shows the failure on the registration that was being resent', () => {
    render(
      <MemoryRouter>
        <TicketsSection
          tickets={[registration()]}
          openEvents={[]}
          ticketsLoading={false}
          registrationEventsLoading={false}
          resendingId={null}
          resendError={{id: registration().id, message: 'Failed to send email. Please try again later.'}}
          onResendTicketEmail={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Failed to send email. Please try again later.');
  });

  it('shows nothing for another registration', () => {
    render(
      <MemoryRouter>
        <TicketsSection
          tickets={[registration()]}
          openEvents={[]}
          ticketsLoading={false}
          registrationEventsLoading={false}
          resendingId={null}
          resendError={{id: 'other', message: 'nope'}}
          onResendTicketEmail={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
