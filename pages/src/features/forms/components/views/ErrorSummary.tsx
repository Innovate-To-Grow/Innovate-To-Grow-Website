import type {MouseEvent} from 'react';

export interface SummaryEntry {
  /** Id of the question's field wrapper; the link moves focus to its first control. */
  fieldId: string;
  label: string;
  message: string;
}

interface ErrorSummaryProps {
  entries: SummaryEntry[];
  headingId: string;
  /** Focus target id: focus moves here after a failed attempt. */
  focusId: string;
}

function focusField(event: MouseEvent<HTMLAnchorElement>, fieldId: string) {
  event.preventDefault();
  const field = document.getElementById(fieldId);
  const control = field?.querySelector<HTMLElement>('.dynamic-form-code-input:enabled')
    ?? field?.querySelector<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea:not([disabled])');
  (control ?? field)?.focus();
}

/** After a failed Next or Submit: every problem on the page, each linking to its question. */
export const ErrorSummary = ({entries, headingId, focusId}: ErrorSummaryProps) => (
  <div
    id={focusId}
    className="itg-notice itg-notice-error dynamic-form-summary"
    tabIndex={-1}
    role="group"
    aria-labelledby={headingId}
  >
    <p className="dynamic-form-summary-title" id={headingId}>
      {entries.length === 1 ? 'Please fix 1 problem:' : `Please fix ${entries.length} problems:`}
    </p>
    <ul className="dynamic-form-summary-list">
      {entries.map((entry) => (
        <li key={entry.fieldId}>
          <a href={`#${entry.fieldId}`} onClick={(event) => focusField(event, entry.fieldId)}>
            {entry.label ? `${entry.label}: ` : ''}
            {entry.message}
          </a>
        </li>
      ))}
    </ul>
  </div>
);
