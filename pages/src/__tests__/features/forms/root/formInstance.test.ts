import {describe, expect, it} from 'vitest';
import {
  instanceAnchor,
  normalizeFormSlug,
  normalizeWidth,
  placementKey,
  resolveOptions,
  resolveView,
  submissionSource,
  type ViewInput,
} from '@/features/forms/components/root/formInstance';
import {definition, memberContext, memberDefinition} from '../fixtures/formFixtures';

const ready = (value = definition()) => ({status: 'ready' as const, definition: value});
const input = (overrides: Partial<ViewInput> = {}): ViewInput => ({
  definition: ready(),
  member: {status: 'idle'},
  embedded: false,
  preview: false,
  standalone: false,
  authResolved: true,
  memberKnown: false,
  ...overrides,
});

describe('form instance helpers', () => {
  it('normalizes slugs, widths and options', () => {
    expect(normalizeFormSlug(' Project-Proposal ')).toBe('project-proposal');
    expect(normalizeFormSlug('a'.repeat(81))).toBeNull();
    expect(normalizeFormSlug(7)).toBeNull();
    expect(normalizeWidth('narrow')).toBe('narrow');
    expect(normalizeWidth('huge')).toBe('standard');
    expect(resolveOptions({slug: 'x', previewMode: true})).toMatchObject({
      mode: 'page',
      embedded: false,
      showTitle: true,
      showDescription: true,
      showProgress: true,
    });
    expect(resolveOptions({slug: 'x', mode: 'standalone', embedded: true, showProgress: false})).toMatchObject({
      mode: 'standalone',
      embedded: true,
      showProgress: false,
    });
  });

  it('identifies placements', () => {
    expect(instanceAnchor('f', undefined)).toBe('dynamic-form-f');
    expect(instanceAnchor('f', {route: '/a', sortOrder: 0})).toBe('dynamic-form-f-0');
    expect(placementKey('standalone', {route: '/a', sortOrder: 1})).toBe('standalone');
    expect(placementKey('page', {route: '/a', sortOrder: 1})).toBe('page:/a:1');
    expect(placementKey('page', undefined)).toBe('inline');
    expect(submissionSource('standalone', undefined)).toEqual({kind: 'standalone'});
    expect(submissionSource('page', {route: '/a', sortOrder: 1})).toEqual({kind: 'page', route: '/a', sort_order: 1});
    expect(submissionSource(undefined, undefined)).toBeNull();
  });
});

describe('view resolution', () => {
  it('follows load, status, embed and access rules in order', () => {
    expect(resolveView(input({definition: {status: 'loading'}})).kind).toBe('loading');
    expect(resolveView(input({definition: {status: 'not_found'}})).kind).toBe('unavailable');
    expect(resolveView(input({definition: {status: 'error'}})).kind).toBe('load_error');
    expect(resolveView(input({standalone: true, definition: ready(definition({standalone_url: null}))})).kind).toBe('unavailable');
    expect(resolveView(input({standalone: true, preview: true, definition: ready(definition({standalone_url: null}))})).kind).toBe('session');
    expect(resolveView(input({definition: ready(definition({status: 'closed'})), embedded: true})).kind).toBe('status');
    expect(resolveView(input({embedded: true})).kind).toBe('embedded');
    expect(resolveView(input())).toMatchObject({kind: 'session', member: null});
  });

  it('uses the synthetic member in previews', () => {
    const context = memberContext();
    expect(resolveView(input({preview: true, member: {status: 'ready', context}}))).toMatchObject({kind: 'session', member: context});
    expect(resolveView(input({preview: true}))).toMatchObject({kind: 'session', member: null});
  });

  it('gates member forms', () => {
    const gated = (overrides: Partial<ViewInput>) => resolveView(input({definition: ready(memberDefinition()), ...overrides})).kind;
    expect(gated({authResolved: false})).toBe('loading');
    expect(gated({})).toBe('sign_in');
    expect(gated({memberKnown: true, member: {status: 'loading'}})).toBe('loading');
    expect(gated({memberKnown: true, member: {status: 'error'}})).toBe('member_error');
    expect(gated({memberKnown: true, member: {status: 'ready', context: memberContext({eligibility: {eligible: false, code: 'x', detail: undefined as never}})}})).toBe('not_eligible');
    expect(gated({memberKnown: true, member: {status: 'ready', context: memberContext({eligibility: undefined as never})}})).toBe('session');
  });
});
