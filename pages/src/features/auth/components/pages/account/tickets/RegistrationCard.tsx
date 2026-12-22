import {useEffect, useRef, useState} from 'react';
import type {Registration} from '@/features/events/api';
import {formatEventDateRange} from '@/lib/format/eventDates';

/** The ticket barcode at full screen width, so a door scanner can read it off a phone. */
const BarcodeOverlay = ({src, onClose}: {src: string; onClose: () => void}) => {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  return (
    <div className="account-ticket-barcode-overlay" role="dialog" aria-modal="true" aria-label="Ticket barcode" onClick={onClose}>
      <img src={src} alt="Ticket barcode" />
      <button ref={closeRef} type="button" className="itg-btn itg-btn-outline" onClick={onClose}>
        Close
      </button>
    </div>
  );
};

export interface ResendError {
  id: string;
  message: string;
}

export const RegistrationCard = ({
  ticket,
  resendingId,
  resendError,
  onResendTicketEmail,
}: {
  ticket: Registration;
  resendingId: string | null;
  resendError: string | null;
  onResendTicketEmail: (registrationId: string) => void;
}) => {
  const [barcodeExpanded, setBarcodeExpanded] = useState(false);

  return (
    <div className="account-ticket-card">
      <div className="account-ticket-name">{ticket.event.name}</div>
      <div className="account-ticket-detail">
        <strong>Date:</strong> {formatEventDateRange(ticket.event.date, ticket.event.end_date)}
      </div>
      <div className="account-ticket-detail">
        <strong>Location:</strong> {ticket.event.location}
      </div>
      <div className="account-ticket-detail">
        <strong>Ticket:</strong> {ticket.ticket.name}
      </div>
      <div className="account-ticket-code">{ticket.ticket_code}</div>
      <button
        type="button"
        className="account-ticket-barcode"
        aria-label="Show the ticket barcode full screen"
        onClick={() => setBarcodeExpanded(true)}
      >
        <img src={ticket.barcode_image} alt="Ticket barcode" />
        <span className="account-ticket-barcode-hint" aria-hidden="true">Tap to enlarge</span>
      </button>
      {barcodeExpanded ? <BarcodeOverlay src={ticket.barcode_image} onClose={() => setBarcodeExpanded(false)} /> : null}
      <div className="account-ticket-email-status">
        {ticket.ticket_email_sent_at
          ? `Email sent ${new Date(ticket.ticket_email_sent_at).toLocaleString()}`
          : ticket.ticket_email_error
            ? `Email failed: ${ticket.ticket_email_error}`
            : 'Email not sent'}
      </div>
      <button
        type="button"
        className="itg-btn itg-btn-outline account-outline-btn"
        disabled={resendingId === ticket.id}
        onClick={() => onResendTicketEmail(ticket.id)}
      >
        {resendingId === ticket.id ? 'Sending...' : 'Resend Ticket Email'}
      </button>
      {resendError ? <div className="auth-alert error" role="alert">{resendError}</div> : null}
    </div>
  );
};
