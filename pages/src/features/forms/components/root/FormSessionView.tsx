import {useEffect} from 'react';
import {usePrincipalBoundAnswers} from '../extensions/extensionRules';
import {focusTargetId} from '../state/model/formState';
import type {SessionSetup} from '../state/session/sessionSetup';
import {writeStash} from '../state/session/stash';
import {useFormSession} from '../state/session/useFormSession';
import {FileAnswersContext} from '../uploads/uploadEntries';
import {SignInPrompt} from '../views/AccessGate';
import {ConfirmationView} from '../views/ConfirmationView';
import {ExistingResponse} from '../views/FormNotices';
import {FormPageView} from '../views/FormPageView';

interface FormSessionViewProps {
  setup: SessionSetup;
  /** This instance's DOM id prefix. */
  prefix: string;
  showProgress: boolean;
  /** Heading level of section titles. */
  sectionLevel: number;
  /** A Login Required form whose member signed out (or whose session ended) while it was open. */
  signedOut: boolean;
  loginPath: string;
}

/** The live form of one instance: the confirmation, a sign-in interruption, an earlier response, or the form. */
export const FormSessionView = ({setup, prefix, showProgress, sectionLevel, signedOut, loginPath}: FormSessionViewProps) => {
  const session = useFormSession(setup);
  const {state, progress} = session;
  const {definition, member, preview} = setup;
  // A sign-in or sign-out drops the previous visitor's proofs, uploads and open account edits (E2).
  usePrincipalBoundAnswers(definition.items, state.answers, session.change);
  const focus = state.focus;
  // Each focus request (a failed attempt, a page change, a result) moves focus once, inside this instance.
  useEffect(() => {
    if (focus) document.getElementById(focusTargetId(prefix, focus.target))?.focus();
  }, [focus, prefix]);

  const multiple = definition.settings.submission_limit_mode !== 'one_per_account';
  if (state.phase === 'submitted' && state.result) {
    const result = state.result;
    const open = result.form_open !== false && !(progress.status.kind === 'error' && progress.status.denied === 'form');
    return (
      <ConfirmationView
        result={result}
        preview={preview}
        focusId={focusTargetId(prefix, 'result')}
        progress={progress.status}
        canEdit={open && progress.canEdit && Boolean(result.editable_until)}
        onEdit={() => void progress.editResponse(result.id)}
        onAnother={preview || (open && multiple && !state.editingResponseId) ? session.startOver : null}
      />
    );
  }

  if (signedOut || state.signInRequired) {
    return (
      <SignInPrompt
        definition={definition}
        loginPath={loginPath}
        message="Your session has ended. Sign in again to submit your answers."
        onSignIn={() => writeStash(setup.slug, setup.placementKey, setup.owner, definition.items, state.answers)}
      />
    );
  }

  const existing = preview || state.editingResponseId ? null : (member?.existing_response ?? null);
  const existingView = existing ? (
    <ExistingResponse
      submittedAt={existing.submitted_at}
      limited={!multiple}
      canEdit={existing.can_edit && progress.canEdit}
      busy={progress.status.kind === 'busy' || state.phase === 'submitting'}
      onEdit={() => void progress.editResponse(existing.id)}
    />
  ) : null;
  if (existingView && !multiple) {
    return (
      <>
        {existingView}
        {progress.status.kind === 'error' ? <p className="itg-error" role="alert">{progress.status.message}</p> : null}
      </>
    );
  }
  return (
    <FileAnswersContext.Provider value={state}>
      <FormPageView
        session={session}
        setup={setup}
        prefix={prefix}
        showProgress={showProgress}
        sectionLevel={sectionLevel}
        existing={existingView}
      />
    </FileAnswersContext.Provider>
  );
};
