import {render} from '@testing-library/react';
import {ExtensionHarness, type ExtensionSetup} from './ExtensionHarness';

/** Renders the harness; `update` re-renders it with changed setup (another member, a reloaded context). */
export function renderExtension(setup: ExtensionSetup) {
  const view = render(<ExtensionHarness setup={setup} />);
  return {...view, update: (next: Partial<ExtensionSetup>) => view.rerender(<ExtensionHarness setup={{...setup, ...next}} />)};
}

export const answerOf = (): unknown => JSON.parse(document.querySelector('[data-testid="value"]')?.textContent ?? 'null');
export const errorOf = (): string => document.querySelector('[data-testid="error"]')?.textContent ?? '';
