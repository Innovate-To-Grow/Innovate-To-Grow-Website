/// <reference types="node" />
// Drift guard between the server's field-type registry and the builder's client-side rules. builder-metadata.json is
// a checked-in copy of builder_metadata() (a Django test keeps it current: see
// src/apps/dynamic_forms/tests/schema/registry/test_metadata_fixture.py for how to regenerate it). Here every
// per-type "checks" entry must be enforced by builder/validate.js with the server's message, and every cross-field
// rule of validate.js must still exist on the server.

import {beforeAll, describe, expect, it} from 'vitest';

import {readRepoFile} from '@/__tests__/core/adminStatic';

type Check = Record<string, unknown> & {rule: string; message: string};
interface ConfigSpec {key: string; kind: string; default: unknown; required: boolean}
interface TypeSpec {type: string; category: string; config: ConfigSpec[]; checks: Check[]}
interface Validate {
  run: (store: unknown, accessMode: string) => {byId: Record<string, string[]>; count: number};
  ORDERED: Array<[string, string, string]>;
  REQUIRES: Array<[string, string, string]>;
}

const JS_ROOT = 'src/apps/dynamic_forms/static/dynamic_forms/js/builder/';
const metadata = JSON.parse(readRepoFile('pages/src/__tests__/core/admin/dynamicFormsRegistry/builder-metadata.json'));
const TYPES: TypeSpec[] = metadata.field_types;
const OPTIONS = [{id: 'o_a', label: 'A'}, {id: 'o_b', label: 'B'}, {id: 'o_c', label: 'C'}];
// A low/high pair that violates "low <= high" for each config kind.
const REVERSED: Record<string, [unknown, unknown]> = {
  int: [5, 1],
  number: [5, 1],
  date: ['2026-12-31', '2026-01-01'],
  time: ['18:00', '09:00'],
  datetime: ['2026-12-31T10:00', '2026-01-01T10:00'],
};

let validate: Validate;

beforeAll(() => {
  ['util.js', 'text-rules.js', 'validate.js'].forEach((name) => window.eval(readRepoFile(JS_ROOT + name)));
  validate = (window as unknown as {ITGDynamicFormBuilder: {validate: Validate}}).ITGDynamicFormBuilder.validate;
});

/** A valid config for `spec`: registry defaults, three options, and a value for every required setting. */
function baseConfig(spec: TypeSpec): Record<string, unknown> {
  const config: Record<string, unknown> = {};
  spec.config.forEach((field) => {
    if (field.kind === 'options') config[field.key] = OPTIONS;
    else if (field.required && field.default == null) config[field.key] = 'I agree to the terms.';
    else config[field.key] = field.default;
  });
  return config;
}

function errorsFor(spec: TypeSpec, overrides: Record<string, unknown>): string[] {
  const item = {
    id: 'q_aaaaaaaa', type: spec.type, label: 'Question', help_text: '', placeholder: '', required: false, default: null,
    error_message: '', config: {...baseConfig(spec), ...overrides}, source: 'user_input',
    account: {profile_field: null, allow_inline_edit: true}, verification: {mode: 'none', accept_account_verified: true},
  };
  const store = {items: () => [item], specOf: () => spec};
  return validate.run(store, 'public').byId[item.id] ?? [];
}

const kindOf = (spec: TypeSpec, key: string): string => spec.config.find((field) => field.key === key)?.kind ?? '';

/** Config overrides that must make `check` fail, paired with the message the server gives. */
function violations(spec: TypeSpec, check: Check): Array<[Record<string, unknown>, string]> {
  const reversed = (low: string, high: string) => {
    const [big, small] = REVERSED[kindOf(spec, low)] ?? [];
    expect(big, `no reversed sample for the "${kindOf(spec, low)}" setting ${spec.type}.${low}`).toBeDefined();
    return {[low]: big, [high]: small};
  };
  switch (check.rule) {
    case 'ordered':
      return [[reversed(String(check.low), String(check.high)), check.message]];
    case 'requires':
      return [[{[String(check.key)]: kindOf(spec, String(check.key)) === 'bool' ? true : 'Terms', [String(check.needs)]: kindOf(spec, String(check.needs)) === 'bool' ? false : ''}, check.message]];
    case 'whole_bounds':
      return [[{[String(check.when)]: true, ...Object.fromEntries((check.keys as string[]).map((key, index) => [key, index + 1.5]))}, check.message]];
    case 'selection_limits':
      return [
        [{[String(check.low)]: 2, [String(check.high)]: 1}, check.message],
        [{[String(check.high)]: OPTIONS.length + 1}, String(check.count_message)],
      ];
    default:
      throw new Error(`validate.js has no client-side mirror of the "${check.rule}" check of ${spec.type}: add one and a case here.`);
  }
}

describe('builder metadata fixture and validate.js agree', () => {
  it('has the shape builder_metadata() produces', () => {
    expect(TYPES.length).toBeGreaterThan(20);
    expect(TYPES.filter((spec) => spec.checks.length).map((spec) => spec.type)).toEqual(
      expect.arrayContaining(['short_text', 'number', 'checkboxes', 'consent']));
  });

  it.each(TYPES.map((spec) => [spec.type, spec] as const))('%s: a valid default config passes', (_type, spec) => {
    if (spec.category === 'layout') return;
    expect(errorsFor(spec, {})).toEqual([]);
  });

  const checked = TYPES.flatMap((spec) => spec.checks.map((check) => [`${spec.type} ${check.rule}`, spec, check] as const));
  it.each(checked)('%s: enforced client-side with the server message', (_name, spec, check) => {
    for (const [overrides, message] of violations(spec, check)) expect(errorsFor(spec, overrides)).toContain(message);
  });

  it('keeps no client-side cross-field rule the server no longer has', () => {
    const checks = TYPES.flatMap((spec) => spec.checks);
    const ordered = checks.filter((check) => check.rule === 'ordered' || check.rule === 'selection_limits');
    const requires = checks.filter((check) => check.rule === 'requires');
    for (const [low, high, message] of validate.ORDERED) {
      expect(ordered, `validate.js ORDERED ${low}/${high}`).toContainEqual(expect.objectContaining({low, high, message}));
    }
    for (const [key, needs, message] of validate.REQUIRES) {
      expect(requires, `validate.js REQUIRES ${key}/${needs}`).toContainEqual(expect.objectContaining({key, needs, message}));
    }
  });
});
