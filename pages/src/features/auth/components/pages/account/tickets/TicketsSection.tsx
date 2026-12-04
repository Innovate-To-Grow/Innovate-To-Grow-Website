import {Link} from 'react-router';
import type {EventRegistrationSummary, Registration} from '@/features/events/api';
import {formatEventDateRange, isEventPast} from '@/lib/format/eventDates';
import {RegistrationCard, type ResendError} from './RegistrationCard';

interface TicketsSectionProps {
  tickets: Registration[];
  openEvents: EventRegistrationSummary[];
  ticketsLoading: boolean;
  registrationEventsLoading: boolean;
  resendingId: string | null;
  resendError?: ResendError | null;
  onResendTicketEmail: (registrationId: string) => void;
}

/** A registration for an event that is over: a record, with no barcode to present or email to resend. */
const PastRegistrationCard = ({ticket}: {ticket: Registration}) => (
  <div className="account-ticket-card account-ticket-card--past">
    <div className="account-open-reg-header">
      <div className="account-ticket-name">{ticket.event.name}</div>
      <span className="itg-tag account-ticket-past-badge">Past event</span>
    </div>
    <div className="account-ticket-detail">
      <strong>Date:</strong> {formatEventDateRange(ticket.event.date, ticket.event.end_date)}
    </div>
    <div className="account-ticket-detail">
      <strong>Location:</strong> {ticket.event.location}
    </div>
    <div className="account-ticket-detail">
      <strong>Ticket:</strong> {ticket.ticket.name}
    </div>
  </div>
);

const OpenRegistrationCard = ({event}: {event: EventRegistrationSummary}) => {
  const location = event.location?.trim() ?? '';
  const description = event.description?.trim() ?? '';
  const showDescription = Boolean(description && description !== location);

  return (
    <div className="account-ticket-card account-open-registration-card">
      <div className="account-open-reg-header">
        <h3 className="account-open-reg-title">{event.name}</h3>
        <span className="itg-tag itg-tag-new account-open-reg-badge">Open</span>
      </div>
      <p className="account-open-reg-lead">You are not registered yet. Use the button below to complete registration.</p>
      <ul className="account-open-reg-details">
        <li>
          <span className="account-open-reg-detail-label">Date</span>
          <span className="account-open-reg-detail-value">{formatEventDateRange(event.date, event.end_date)}</span>
        </li>
        <li>
          <span className="account-open-reg-detail-label">Location</span>
          <span className="account-open-reg-detail-value">{location || '—'}</span>
        </li>
      </ul>
      {showDescription ? <p className="account-open-reg-description">{description}</p> : null}
      <div className="account-open-reg-actions">
        <Link to={`/event-registration?event=${encodeURIComponent(event.slug)}`} className="itg-btn itg-btn-outline account-open-reg-cta">
          Register for this event
        </Link>
      </div>
    </div>
  );
};

export const TicketsSection = ({
  tickets,
  openEvents,
  ticketsLoading,
  registrationEventsLoading,
  resendingId,
  resendError,
  onResendTicketEmail,
}: TicketsSectionProps) => {
  const loading = ticketsLoading || registrationEventsLoading;
  const registrationsByEventId = new Map(tickets.map((ticket) => [ticket.event.id, ticket]));
  const openUnregisteredEvents = openEvents.filter((event) => !registrationsByEventId.has(event.id) && !event.registration);
  const ticketIds = new Set(tickets.map((ticket) => ticket.id));
  const openEventRegistrations = openEvents
    .map((event) => event.registration)
    .filter((registration): registration is Registration => registration !== null && !ticketIds.has(registration.id));
  const allRegistrations = [...tickets, ...openEventRegistrations];
  const upcomingRegistrations = allRegistrations.filter((ticket) => !isEventPast(ticket.event.date, ticket.event.end_date));
  const pastRegistrations = allRegistrations.filter((ticket) => isEventPast(ticket.event.date, ticket.event.end_date));
  const hasRows = openUnregisteredEvents.length > 0 || allRegistrations.length > 0;

  return (
    <div className="itg-panel account-section">
      <h2 className="account-section-title">Event Registrations</h2>
      {loading ? (
        <p className="account-status-text">Loading registrations...</p>
      ) : !hasRows ? (
        <p className="account-status-text">No open registrations right now, and no past event registrations on this account.</p>
      ) : (
        <div className="account-ticket-list">
          {openUnregisteredEvents.map((event) => (
            <OpenRegistrationCard key={event.id} event={event} />
          ))}
          {upcomingRegistrations.map((ticket) => (
            <RegistrationCard
              key={ticket.id}
              ticket={ticket}
              resendingId={resendingId}
              resendError={resendError?.id === ticket.id ? resendError.message : null}
              onResendTicketEmail={onResendTicketEmail}
            />
          ))}
          {pastRegistrations.length > 0 ? (
            <>
              <h3 className="account-subsection-title account-ticket-past-title">Past Events</h3>
              {pastRegistrations.map((ticket) => (
                <PastRegistrationCard key={ticket.id} ticket={ticket} />
              ))}
            </>
          ) : null}
        </div>
      )}
    </div>
  );
};
