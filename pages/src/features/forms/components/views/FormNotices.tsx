import type {FormNoticeKind} from '../state/model/formState';

const NOTICE_TEXT: Record<FormNoticeKind, string> = {
  stale: 'This form was updated. Please review your answers.',
  restored: 'Your answers were restored.',
  draft_restored: 'Your saved progress was restored.',
  draft_saved: 'Your progress was saved.',
  draft_discarded: 'Your saved progress was discarded.',
  editing: 'You are editing your submitted response.',
};

interface FormNoticeProps {
  kind: FormNoticeKind;
  focusId: string;
  /** Offered with a restored draft: start over from an empty form (deletes the saved progress). */
  onDiscardDraft?: () => void;
  discardBusy?: boolean;
  /** With `stale`: questions whose files or verification the update cleared. */
  cleared?: string[];
}

/** One line about what just happened to the answers (restored, saved, the form changed...). */
export const FormNotice = ({kind, focusId, onDiscardDraft, discardBusy = false, cleared = []}: FormNoticeProps) => (
  <div
    id={focusId}
    tabIndex={-1}
    role="status"
    className={`itg-notice dynamic-form-notice${kind === 'stale' ? ' itg-notice-warning' : ''}`}
  >
    <p>{NOTICE_TEXT[kind]}</p>
    {kind === 'stale' && cleared.length ? (
      <p>Files and verifications could not be kept. Add them again for: {cleared.join(', ')}.</p>
    ) : null}
    {kind === 'draft_restored' && onDiscardDraft ? (
      <button type="button" className="itg-btn itg-btn-text" onClick={onDiscardDraft} disabled={discardBusy}>
        Discard saved progress
      </button>
    ) : null}
  </div>
);

interface ExistingResponseProps {
  submittedAt: string;
  /** One response per account: the form itself is not offered again. */
  limited: boolean;
  canEdit: boolean;
  busy: boolean;
  onEdit: () => void;
}

/** The member already responded: say so, and offer editing while the form allows it. */
export const ExistingResponse = ({submittedAt, limited, canEdit, busy, onEdit}: ExistingResponseProps) => {
  const date = new Date(submittedAt);
  const when = Number.isNaN(date.getTime()) ? '' : ` on ${date.toLocaleDateString('en-US', {dateStyle: 'long'})}`;
  return (
    <div className="itg-notice dynamic-form-existing" role="status">
      <p>{limited ? `You have already submitted this form${when}.` : `You submitted a response${when}.`}</p>
      {canEdit ? (
        <button type="button" className="itg-btn itg-btn-outline" onClick={onEdit} disabled={busy}>
          Edit your response
        </button>
      ) : null}
    </div>
  );
};
