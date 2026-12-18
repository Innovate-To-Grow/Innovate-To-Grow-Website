import {useEffect, useRef, type KeyboardEvent} from 'react';

/**
 * Inline steps (codes, account edits, new contacts) sit inside the form element: Enter in one of their inputs acts on
 * the step itself and never submits the form or moves to its next page.
 */
export function keepEnterInside(action: () => void) {
  return (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== 'Enter' || (event.target as HTMLElement).tagName !== 'INPUT') return;
    event.preventDefault();
    action();
  };
}

/**
 * When an inline step closes while it held the focus (the focused control went away with it), the focus moves to
 * `target` instead of falling back to the page. Focus the visitor moved elsewhere meanwhile is left alone.
 */
export function useReturnFocus(open: boolean, target: () => HTMLElement | null | undefined): void {
  const wasOpen = useRef(open);
  useEffect(() => {
    const closed = wasOpen.current && !open;
    wasOpen.current = open;
    if (!closed) return;
    const active = document.activeElement;
    if (!active || active === document.body) target()?.focus();
  });
}
