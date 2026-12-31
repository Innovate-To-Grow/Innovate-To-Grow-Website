import {useCallback, useState, type ReactNode} from 'react';
import {FormLayoutBlock} from '../fields/shell/FormLayoutBlock';
import {FormQuestion} from '../fields/shell/FormQuestion';
import {questionIds} from '../fields/shell/fieldTypes';
import {focusTargetId} from '../state/model/formState';
import {isQuestion} from '../state/model/items';
import {groupPageItems} from '../state/model/pages';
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
  const fileQuestions = new Set(setup.definition.items.filter((item) => item.type === 'file_upload').map((item) => item.id));
  const removed = Object.entries(state.attachedFiles ?? {}).flatMap(([id, files]) => fileQuestions.has(id) ? [] : files);
  const [approved, setApproved] = useState<string | null>(null);
  const removalKey = JSON.stringify([state.editingResponseId, setup.definition.version.id, removed.map((file) => file.upload_id)]);
  const needsApproval = removed.length > 0 && approved !== removalKey;
  // A sent code replaces this question's previous warning. Submission still requires a verified proof.
  const [codeEntries, setCodeEntries] = useState<Map<string, 'entering' | 'remind'>>(() => new Map());
  const onCodeEntry = useCallback((id: string, open: boolean) => {
    setCodeEntries((previous) => {
      const next = new Map(previous);
      if (open) next.set(id, 'entering');
      else next.delete(id);
      return next;
    });
  }, []);
  const entries: SummaryEntry[] = current.filter(isQuestion).flatMap((item) => {
    const step = codeEntries.get(item.id);
    if (!errors[item.id] || step === 'entering') return [];
    const message = step === 'remind' ? 'Enter the code and select Verify.' : errors[item.id].join(' ');
    return [{fieldId: questionIds(prefix, item.id).field, label: item.label, message}];
  });
  return (
    <form
      className="dynamic-form-body"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (codeEntries.size) setCodeEntries(new Map([...codeEntries.keys()].map((id) => [id, 'remind'])));
        // Enter in a field on an earlier page moves on; only the last page submits.
        if (page < pages.length - 1) session.next();
        else if (!needsApproval) session.submit();
      }}
    >
      {state.notice ? (
        <FormNotice
          kind={state.notice}
          focusId={focusTargetId(prefix, 'notice')}
          onDiscardDraft={progress.canSaveDraft ? () => void progress.discard() : undefined}
          discardBusy={progress.status.kind === 'busy' || state.phase === 'submitting'}
          cleared={state.clearedQuestions}
          hasUploads={[...fileQuestions].some((id) => {
            const value = state.answers[id];
            return Array.isArray(value) && value.length > 0;
          })}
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
        {groupPageItems(current).map((group) => {
          const fields = group.items.map((item) =>
            isQuestion(item) ? (
              <FormQuestion
                key={item.id}
                item={item}
                value={state.answers[item.id] ?? null}
                errors={codeEntries.has(item.id) ? undefined : errors[item.id]}
                onCodeEntry={onCodeEntry}
                prefix={prefix}
                onChange={session.change}
                disabled={false}
                member={setup.member}
                preview={setup.preview}
              />
            ) : (
              <FormLayoutBlock key={item.id} item={item} level={sectionLevel} />
            ),
          );
          if (group.kind === 'full') return fields[0];
          return (
            <div className={`dynamic-form-row dynamic-form-row--${group.kind}`} key={group.items[0].id}>
              {fields}
            </div>
          );
        })}
      </div>
      {state.submitError ? (
        <p id={focusTargetId(prefix, 'error')} tabIndex={-1} role="alert" className="itg-notice itg-notice-error dynamic-form-submit-error">
          {state.submitError}
        </p>
      ) : null}
      {removed.length && page === pages.length - 1 ? (
        <div className="itg-notice">
          <p>The form no longer accepts these attachments.</p>
          <ul>{removed.map((file) => <li key={file.upload_id}>{file.name}</li>)}</ul>
          <label>
            <input type="checkbox" checked={!needsApproval} onChange={(event) => setApproved(event.target.checked ? removalKey : null)} />
            I agree to remove these files from my response when I update it.
          </label>
        </div>
      ) : null}
      <PageControls
        needsApproval={needsApproval}
        page={page}
        total={pages.length}
        submitting={state.phase === 'submitting'}
        editing={Boolean(state.editingResponseId)}
        onBack={session.back}
        canSaveDraft={progress.canSaveDraft}
        progress={progress.status}
        onSaveDraft={() => void progress.save()}
      />
    </form>
  );
};
