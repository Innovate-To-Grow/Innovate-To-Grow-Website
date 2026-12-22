import {readFileSync} from 'node:fs';
import {describe, expect, it} from 'vitest';

describe('assistant panel height', () => {
  it('subtracts the launcher offset so the header stays on screen', () => {
    const css = readFileSync('src/features/assistant/components/widget/assistantLauncher.css', 'utf8');
    const rule = css.slice(css.indexOf('.itg-assistant__panel {'));
    const bottom = /bottom:\s*calc\(1rem \+ 56px \+ 0\.75rem\)/.test(rule);
    const maxHeight = /max-height:\s*calc\(100vh - 2rem - 56px - 0\.75rem\)/.test(rule);
    expect(bottom && maxHeight).toBe(true);
  });
});
