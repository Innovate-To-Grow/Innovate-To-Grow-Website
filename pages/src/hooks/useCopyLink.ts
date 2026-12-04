import {useCallback, useEffect, useRef, useState} from 'react';

const STATUS_MS = 4000;

interface CopyLinkMessages {
  copied: string;
  failed: string;
}

/** How the last copy went, for the status line's colour (.itg-success / .itg-error); '' while it shows nothing. */
export type CopyLinkTone = 'success' | 'error' | '';

/** Copies ``text`` from a selected, off-screen field; false when the browser refuses. */
function copyBySelection(text: string): boolean {
  if (typeof document.execCommand !== 'function') return false;
  const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const field = document.createElement('textarea');
  field.value = text;
  field.readOnly = true;
  field.style.position = 'fixed';
  field.style.left = '-9999px';
  document.body.appendChild(field);
  field.focus({preventScroll: true});
  field.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    // Report the failure.
  }
  field.remove();
  previousFocus?.focus({preventScroll: true});
  return ok;
}

/** Copies through the Clipboard API, else by selection (which embeds denied `clipboard-write` still allow). */
async function copyText(text: string): Promise<boolean> {
  try {
    if (window.navigator.clipboard?.writeText) {
      await window.navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall back to copying by selection.
  }
  return copyBySelection(text);
}

/** A message equal to the one showing would leave a live region unchanged and silent; a repeat toggles a trailing
 * no-break space so it is read out again (the grid's announcer does the same). */
const nextStatus = (previous: string, message: string) => (previous === message ? `${message}\u00a0` : message);

/**
 * Copies a link to the clipboard and reports the outcome for a role=status message that clears itself:
 * `status` is the message and `tone` whether the copy worked, both cleared together after four seconds.
 * Copying again while the same message shows changes it (see nextStatus), so the repeat is announced too.
 * `copy` resolves to whether the copy worked, for a caller that also announces it elsewhere.
 */
export function useCopyLink({copied, failed}: CopyLinkMessages) {
  const [outcome, setOutcome] = useState<{status: string; tone: CopyLinkTone}>({status: '', tone: ''});
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = useCallback(
    async (text: string) => {
      const ok = await copyText(text);
      setOutcome((previous) =>
        ok
          ? {status: nextStatus(previous.status, copied), tone: 'success'}
          : {status: nextStatus(previous.status, failed), tone: 'error'},
      );
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setOutcome({status: '', tone: ''}), STATUS_MS);
      return ok;
    },
    [copied, failed],
  );

  return {status: outcome.status, tone: outcome.tone, copy};
}
