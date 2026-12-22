import {readFileSync} from 'node:fs';
import {describe, expect, it} from 'vitest';

describe('legacy-content.css schedule properties', () => {
  it('gives every --schedule-* var() a fallback', () => {
    const css = readFileSync('src/styles/contract/legacy-content.css', 'utf8');
    const bare = css.match(/var\(--schedule-[a-z-]+\)/g);
    expect(bare).toBeNull();
  });
});
