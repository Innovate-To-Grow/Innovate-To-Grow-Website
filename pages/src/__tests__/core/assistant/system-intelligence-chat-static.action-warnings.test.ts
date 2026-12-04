/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import {afterEach, beforeEach, describe, expect, it} from 'vitest';

type ActionCard = {id: string; status: string; title: string; summary: string; warnings?: string[]};

const testDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(testDir, '../../../../..');
const jsDir = resolve(repoRoot, 'src/apps/system_intelligence/static/system_intelligence/js');
const scripts = ['chat-state.js', 'chat-render.js'].map((name) => readFileSync(resolve(jsDir, name), 'utf8'));

function chat(): {renderActionCard: (action: ActionCard) => HTMLElement} {
  return (window as unknown as {SystemIntelligenceChat: {renderActionCard: (action: ActionCard) => HTMLElement}})
    .SystemIntelligenceChat;
}

describe('System Intelligence action card warnings', () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <script id="si-chat-config" type="application/json">
        {"uuidPlaceholder": "00000000-0000-0000-0000-000000000000", "urls": {
          "fullPreview": "/admin/system-intelligence/actions/00000000-0000-0000-0000-000000000000/preview/full/"}}
      </script>
      <div data-si-root></div><section data-si-messages></section>
    `;
    scripts.forEach((script) => window.eval(script));
  });

  afterEach(() => {
    Reflect.deleteProperty(window, 'SystemIntelligenceChat');
    document.body.replaceChildren();
  });

  it('shows each warning as text', () => {
    const warning = 'Embed widget "<b>sponsors</b>" referenced 1 removed block(s) and now shows nothing.';
    const card = chat().renderActionCard({id: 'a1', status: 'applied', title: 'Update', summary: 'Done', warnings: [warning]});

    const shown = card.querySelectorAll('.si-action-warning');
    expect(shown).toHaveLength(1);
    expect(shown[0].getAttribute('role')).toBe('note');
    expect(shown[0].querySelector('strong')?.textContent).toBe('Warning: ');
    expect(shown[0].querySelector('span')?.textContent).toBe(warning);
    expect(card.querySelector('b')).toBeNull();
  });

  it('renders no warning element when there are none', () => {
    const card = chat().renderActionCard({id: 'a2', status: 'pending', title: 'Update', summary: 'Review'});

    expect(card.querySelector('.si-action-warning')).toBeNull();
  });
});
