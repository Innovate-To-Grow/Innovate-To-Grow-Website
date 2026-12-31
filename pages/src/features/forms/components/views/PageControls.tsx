import type {ProgressStatus} from '../state/session/useSavedProgress';

interface FormProgressProps {
  page: number;
  total: number;
  id: string;
}

/** "Page 2 of 3" with a progress bar, for multi-page forms that show their progress. */
export const FormProgress = ({page, total, id}: FormProgressProps) => (
  <div className="dynamic-form-progress">
    <p className="dynamic-form-progress-text" id={id}>
      Page {page + 1} of {total}
    </p>
    <progress className="dynamic-form-progress-bar" max={total} value={page + 1} aria-labelledby={id} />
  </div>
);

interface PageControlsProps {
  page: number;
  total: number;
  submitting: boolean;
  needsApproval?: boolean;
  editing: boolean;
  onBack: () => void;
  canSaveDraft: boolean;
  progress: ProgressStatus;
  onSaveDraft: () => void;
}

/** Back / Next between pages, Submit on the last one, and Save progress when the form allows it. */
export const PageControls = (props: PageControlsProps) => {
  const {page, total, submitting, editing, progress} = props;
  const last = page >= total - 1;
  const busy = progress.kind === 'busy';
  let submitLabel = editing ? 'Update response' : 'Submit';
  if (submitting) submitLabel = editing ? 'Updating…' : 'Submitting…';
  return (
    <div className="dynamic-form-controls">
      {page > 0 ? (
        <button type="button" className="itg-btn itg-btn-outline" onClick={props.onBack} disabled={submitting}>
          Back
        </button>
      ) : null}
      {last ? (
        <button
          type="submit"
          className="itg-btn itg-btn-primary"
          disabled={busy || submitting || props.needsApproval}
          aria-busy={submitting || undefined}
        >
          {submitLabel}
        </button>
      ) : (
        <button type="submit" className="itg-btn itg-btn-primary">
          Next
        </button>
      )}
      {props.canSaveDraft ? (
        <button type="button" className="itg-btn itg-btn-text" onClick={props.onSaveDraft} disabled={busy || submitting}>
          Save progress
        </button>
      ) : null}
      {progress.kind === 'error' ? (
        <p className="itg-error dynamic-form-progress-error" role="alert">
          {progress.message}
        </p>
      ) : null}
    </div>
  );
};
