import type {SubmitResult} from '@/features/forms/api';
import {formatFormDateTime} from '../state/model/definition';

export const DEFAULT_CONFIRMATION = 'Thank you! Your response has been recorded.';

interface ConfirmationViewProps {
  result: SubmitResult;
  preview: boolean;
  focusId: string;
  /** The member may still change this response (until `editable_until`). */
  canEdit: boolean;
  onEdit: () => void;
  /** Offer a fresh, empty form (forms that accept several responses). */
  onAnother: (() => void) | null;
}

/** After a successful submission: the confirmation message, and what the respondent can do next. */
export const ConfirmationView = ({result, preview, focusId, canEdit, onEdit, onAnother}: ConfirmationViewProps) => {
  const message = result.confirmation?.message?.trim() || DEFAULT_CONFIRMATION;
  const until = formatFormDateTime(result.editable_until);
  return (
    <div
      id={focusId}
      tabIndex={-1}
      role="status"
      className={`itg-notice ${preview ? 'itg-notice-warning' : 'itg-notice-success'} dynamic-form-confirmation`}
    >
      {preview ? (
        <>
          <strong className="dynamic-form-preview-note">Preview — nothing was submitted.</strong>
          <div className="dynamic-form-example">
            <p className="itg-field-hint">Confirmation message shown to respondents</p>
            <p className="dynamic-form-text">{message}</p>
          </div>
        </>
      ) : <p className="dynamic-form-text">{message}</p>}
      {preview && result.confirmation?.type === 'redirect' ? (
        <p>After submitting, visitors are taken to the page this form redirects to.</p>
      ) : null}
      {canEdit && until ? <p>You can edit your response until {until}.</p> : null}
      <div className="dynamic-form-controls">
        {canEdit && until ? (
          <button type="button" className="itg-btn itg-btn-outline" onClick={onEdit}>
            Edit your response
          </button>
        ) : null}
        {onAnother ? (
          <button type="button" className="itg-btn itg-btn-text" onClick={onAnother}>
            {preview ? 'Start over' : 'Submit another response'}
          </button>
        ) : null}
      </div>
    </div>
  );
};
