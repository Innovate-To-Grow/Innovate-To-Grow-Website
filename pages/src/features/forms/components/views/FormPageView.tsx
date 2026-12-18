import type {ReactNode} from 'react';
import {FormLayoutBlock} from '../fields/shell/FormLayoutBlock';
import {FormQuestion} from '../fields/shell/FormQuestion';
import {questionIds} from '../fields/shell/fieldTypes';
import {focusTargetId} from '../state/model/formState';
import {isQuestion} from '../state/model/items';
import type {SessionSetup} from '../state/session/sessionSetup';
import type {FormSessionApi} from '../state/session/useFormSession';
import {ErrorSummary, type SummaryEntry} from './ErrorSummary';
import {FormNotice} from './FormNotices';
import {FormProgress, PageControls} from './PageControls';

interface FormPageViewProps {
  session: FormSessionApi;
  setup: SessionSetup;
  prefix: string;
  showProgress: boolean;
  sectionLevel: number;
  /** The member's earlier response, when the form takes several. */
  existing: ReactNode;
}

/** The form element: notices, progress, error summary, the current page's items, errors and controls. */
export const FormPageView = ({session, setup, prefix, showProgress, sectionLevel, existing}: FormPageViewProps) => {
  const {state, pages, page, errors, progress} = session;
  const current = pages[page] ?? [];
  const multiPage = pages.length > 1;
  const entries: SummaryEntry[] = current.filter(isQuestion).flatMap((item) =>
    errors[item.id] ? [{fieldId: questionIds(prefix, item.id).field, label: item.label, message: errors[item.id].join(' ')}] : [],
  );
  return (
    <form
      className="dynamic-form-body"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        // Enter in a field on an earlier page moves on; only the last page submits.
        if (page < pages.length - 1) session.next();
        else session.submit();
      }}
    >
      {state.notice ? (
        <FormNotice
          kind={state.notice}
          focusId={focusTargetId(prefix, 'notice')}
          onDiscardDraft={progress.canSaveDraft ? () => void progress.discard() : undefined}
          discardBusy={progress.status.kind === 'busy'}
          cleared={state.clearedQuestions}
        />
      ) : null}
      {existing}
      {showProgress && multiPage ? <FormProgress page={page} total={pages.length} id={`${prefix}-progress`} /> : null}
      {state.showSummary && entries.length ? (
        <ErrorSummary entries={entries} headingId={`${prefix}-summary`} focusId={focusTargetId(prefix, 'summary')} />
      ) : null}
      <div
        id={focusTargetId(prefix, 'page')}
        tabIndex={-1}
        className="dynamic-form-page"
        role={multiPage ? 'group' : undefined}
        aria-label={multiPage ? `Page ${page + 1} of ${pages.length}` : undefined}
      >
        {current.map((item) =>
          isQuestion(item) ? (
            <FormQuestion
              key={item.id}
              item={item}
              value={state.answers[item.id] ?? null}
              errors={errors[item.id]}
              prefix={prefix}
              onChange={session.change}
              disabled={false}
              member={setup.member}
              preview={setup.preview}
            />
          ) : (
            <FormLayoutBlock key={item.id} item={item} level={sectionLevel} />
          ),
        )}
      </div>
      {state.submitError ? (
        <p id={focusTargetId(prefix, 'error')} tabIndex={-1} role="alert" className="itg-notice itg-notice-error dynamic-form-submit-error">
          {state.submitError}
        </p>
      ) : null}
      <PageControls
        page={page}
        total={pages.length}
        submitting={state.phase === 'submitting'}
        editing={Boolean(state.editingResponseId)}
        onBack={session.back}
        onNext={session.next}
        canSaveDraft={progress.canSaveDraft}
        progress={progress.status}
        onSaveDraft={() => void progress.save()}
      />
    </form>
  );
};
