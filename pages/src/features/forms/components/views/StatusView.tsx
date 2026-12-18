import {LoadingIndicator} from '@/components/LoadingIndicator';
import type {FormDefinition} from '@/features/forms/api';
import {formatFormDateTime} from '../state/model/definition';

export const UNAVAILABLE_MESSAGE = 'This form is no longer available.';

/** A form that is not taking responses: scheduled, closed or archived. */
export const StatusView = ({definition}: {definition: FormDefinition}) => {
  let message: string;
  if (definition.status === 'scheduled') {
    const opens = formatFormDateTime(definition.opens_at);
    message = opens ? `This form opens on ${opens}.` : 'This form is not open for responses yet.';
  } else if (definition.status === 'closed') {
    message = definition.closed_message.trim() || 'This form is no longer accepting responses.';
  } else {
    message = UNAVAILABLE_MESSAGE;
  }
  return (
    <div className="itg-notice dynamic-form-status" role="status">
      <p className="dynamic-form-text">{message}</p>
    </div>
  );
};

/** The form cannot be shown here: unknown, unpublished, removed, or not offered on its own page. */
export const FormUnavailable = ({preview = false}: {preview?: boolean}) => (
  <div className="itg-notice dynamic-form-status" role="status">
    <p>
      {preview
        ? 'Preview: this form is not published, so visitors would see "This form is no longer available."'
        : UNAVAILABLE_MESSAGE}
    </p>
  </div>
);

/** The form (or the member's information) could not be loaded; the visitor may try again. */
export const FormLoadError = ({message, onRetry}: {message: string; onRetry: () => void}) => (
  <div className="itg-notice itg-notice-error dynamic-form-status" role="alert">
    <p>{message}</p>
    <button type="button" className="itg-btn itg-btn-outline" onClick={onRetry}>
      Try again
    </button>
  </div>
);

export const FormLoading = ({label = 'Loading form…'}: {label?: string}) => (
  <div className="dynamic-form-loading" role="status">
    <LoadingIndicator label={label} />
  </div>
);
