import {useRef} from 'react';
import type {FormTrustedChannel} from '@/features/forms/api';
import {joinIds} from '../../fields/shell/fieldTypes';
import {keepEnterInside, useReturnFocus} from '../../verification/inlineStep';
import {partsText} from './profileFields';
import {StepUpPanel} from './StepUpPanel';
import type {ProfileEdit} from './useProfileEdit';

interface ProfileEditorProps {
  edit: ProfileEdit;
  itemId: string;
  idBase: string;
  channels: FormTrustedChannel[];
  /** The account has no value yet: the inputs are the way to add it. */
  adding: boolean;
  disabled: boolean;
}

/** The inline account edit: one input per account field, what saving does, Cancel and Verify & Save. */
export const ProfileEditor = ({edit, itemId, idBase, channels, adding, disabled}: ProfileEditorProps) => {
  const {parts, state} = edit;
  const errorId = `${idBase}-error`;
  const noticeId = `${idBase}-notice`;
  const busy = state.saving || disabled;
  const saveButton = useRef<HTMLButtonElement>(null);
  // Back from "Confirm it's you" (cancelled, or the save needs another look): focus returns to Verify & Save.
  useReturnFocus(state.confirming, () => saveButton.current);
  const dirty = parts.some((part) => (state.draft[part.key] ?? '').trim() !== (state.baseline[part.key] ?? ''));
  return (
    <div className="dynamic-form-inline-panel dynamic-form-profile-edit">
      <div className="dynamic-form-profile-inputs" onKeyDown={keepEnterInside(edit.save)}>
        {parts.map((part) => {
          const id = `${idBase}-${part.key}`;
          return (
            <div className="dynamic-form-profile-part" key={part.key}>
              <label className="itg-label" htmlFor={id}>
                {part.label}
                {part.required ? null : <span className="dynamic-form-optional"> (optional)</span>}
              </label>
              <input
                id={id}
                className="itg-input dynamic-form-input"
                type="text"
                autoComplete={part.autoComplete}
                maxLength={part.maxLength}
                value={state.open ? (state.draft[part.key] ?? '') : ''}
                disabled={busy || state.confirming}
                aria-describedby={joinIds(noticeId, state.error && !state.confirming && errorId)}
                onChange={(event) => edit.setPart(part.key, event.target.value)}
              />
            </div>
          );
        })}
      </div>
      <p className="itg-field-hint dynamic-form-account-notice" id={noticeId}>
        {adding ? 'This will be saved to your account. ' : ''}
        Saving will update your account immediately, even if you don&apos;t submit this form.
      </p>
      {state.conflict ? (
        <p className="itg-field-hint dynamic-form-profile-conflict">
          Now in your account: <strong>{partsText(parts, state.conflict) || '(empty)'}</strong>
        </p>
      ) : null}
      {state.error && !state.confirming ? (
        <p className="itg-error dynamic-form-inline-error" id={errorId} role="alert">
          {state.error}
        </p>
      ) : null}
      {state.confirming ? (
        <StepUpPanel
          itemId={itemId}
          idBase={`${idBase}-step-up`}
          channels={channels}
          reason={state.error}
          onGrant={edit.apply}
          onCancel={edit.stopConfirming}
        />
      ) : (
        <div className="dynamic-form-inline-actions">
          {adding && !dirty ? null : (
            <button type="button" className="itg-btn itg-btn-text" onClick={edit.cancel} disabled={state.saving}>
              Cancel
            </button>
          )}
          <button
            type="button"
            className="itg-btn itg-btn-primary"
            ref={saveButton}
            onClick={edit.save}
            disabled={busy || (adding && !dirty)}
            aria-describedby={noticeId}
          >
            {state.saving ? 'Saving…' : 'Verify & Save'}
          </button>
        </div>
      )}
    </div>
  );
};
