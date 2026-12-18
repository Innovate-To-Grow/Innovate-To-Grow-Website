import {afterEach, describe, expect, it, vi} from 'vitest';
import {initSession, newSubmissionKey, previewResult, type SessionSetup} from '@/features/forms/components/state/session/sessionSetup';
import {writeStash} from '@/features/forms/components/state/session/stash';
import {definition, memberContext, question} from '../../fixtures/formFixtures';

const items = [question('q1', 'short_text', {default: 'start'})];
const setup = (overrides: Partial<SessionSetup> = {}): SessionSetup => ({
  slug: 'feedback',
  definition: definition({items, settings: {...definition().settings, allow_save_resume: true}}),
  member: memberContext({draft: {answers: {q1: 'draft'}, updated_at: ''}}),
  preview: false,
  source: null,
  placementKey: 'standalone',
  stashPrincipal: 'member-1',
  owner: 'member-1',
  reloadDefinition: async () => null,
  reloadMember: () => undefined,
  ...overrides,
});

describe('session setup', () => {
  afterEach(() => {
    sessionStorage.clear();
    vi.unstubAllGlobals();
  });

  it('creates UUID v4 keys, also without crypto.randomUUID', () => {
    expect(newSubmissionKey()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    vi.stubGlobal('crypto', {getRandomValues: (bytes: Uint8Array) => bytes.fill(255)});
    expect(newSubmissionKey()).toBe('ffffffff-ffff-4fff-bfff-ffffffffffff');
  });

  it('starts from the stash, then the draft, then the defaults', () => {
    writeStash('feedback', 'standalone', 'member-1', items, {q1: 'stashed'});
    expect(initSession(setup())).toMatchObject({answers: {q1: 'stashed'}, notice: 'restored'});
    sessionStorage.clear();
    expect(initSession(setup())).toMatchObject({answers: {q1: 'draft'}, notice: 'draft_restored'});
    expect(initSession(setup({stashPrincipal: null, preview: true}))).toMatchObject({answers: {q1: 'start'}, notice: null});
    expect(initSession(setup({member: null}))).toMatchObject({answers: {q1: 'start'}, notice: null});
  });

  it('simulates a result for previews', () => {
    expect(previewResult(definition())).toMatchObject({id: 'preview', confirmation: {type: 'message', message: ''}});
  });
});
