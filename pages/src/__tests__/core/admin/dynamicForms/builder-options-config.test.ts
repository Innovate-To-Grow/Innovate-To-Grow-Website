/// <reference types="node" />
// Dynamic form builder: the option list editor (stable ids) and the generic type-setting inputs of every spec kind.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {choice, choose, mountBuilder, press, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

type Option = {id: string; label: string};
const optionsOf = (item: Record<string, unknown>) => (item.config as {options: Option[]}).options;

function mountChoice(extra: Record<string, unknown> = {}) {
  const b = mountBuilder({items: [choice('q_cccccccc', 'Track', [['opt_aaaaaa', 'Design'], ['opt_bbbbbb', 'Build']], extra)]});
  b.action('q_cccccccc', 'toggle').click();
  return b;
}

describe('option editor', () => {
  it('renames an option without changing its id', () => {
    const b = mountChoice({default: 'opt_bbbbbb'});
    const input = b.control('q_cccccccc', 'option|opt_bbbbbb');

    typeInto(input, 'Prototype');

    expect(optionsOf(b.items()[0])).toEqual([{id: 'opt_aaaaaa', label: 'Design'}, {id: 'opt_bbbbbb', label: 'Prototype'}]);
    const defaultSelect = b.control<HTMLSelectElement>('q_cccccccc', 'default');
    expect([...defaultSelect.options].map((option) => option.textContent)).toEqual(['No default', 'Design', 'Prototype']);
    expect(defaultSelect.value).toBe('opt_bbbbbb');
  });

  it('adds options with new unique ids and free labels, Enter adding the next one', () => {
    const b = mountChoice();

    b.action('q_cccccccc', 'option-add').click();
    let options = optionsOf(b.items()[0]);
    expect(options[2]).toEqual({id: expect.stringMatching(/^opt_[0-9a-f]{6}$/), label: 'Option 3'});
    expect(document.activeElement).toBe(b.control('q_cccccccc', `option|${options[2].id}`));

    const event = press(b.control('q_cccccccc', 'option|opt_aaaaaa'), 'Enter');
    expect(event.defaultPrevented).toBe(true);
    options = optionsOf(b.items()[0]);
    expect(options.map((option) => option.label)).toEqual(['Design', 'Option 4', 'Build', 'Option 3']);
    expect(new Set(options.map((option) => option.id)).size).toBe(4);
    expect(document.activeElement).toBe(b.control('q_cccccccc', `option|${options[1].id}`));
  });

  it('reorders options with stable ids and keeps focus on the moved option', () => {
    const b = mountChoice();

    b.action('q_cccccccc', 'option-down|opt_aaaaaa').click();

    expect(optionsOf(b.items()[0]).map((option) => option.id)).toEqual(['opt_bbbbbb', 'opt_aaaaaa']);
    // Now last, its "down" button is disabled, so focus falls back to the option's input.
    expect(document.activeElement).toBe(b.control('q_cccccccc', 'option|opt_aaaaaa'));
    expect(b.live()).toBe('Option moved to position 2.');
    expect(b.action('q_cccccccc', 'option-up|opt_bbbbbb').disabled).toBe(true);
  });

  it('removes an option, drops it from the default and never reuses its id', () => {
    const b = mountBuilder({items: [choice('q_cccccccc', 'Tracks', [['opt_aaaaaa', 'A'], ['opt_bbbbbb', 'B']], {
      type: 'checkboxes', default: ['opt_aaaaaa', 'opt_bbbbbb']})]});
    b.action('q_cccccccc', 'toggle').click();

    b.action('q_cccccccc', 'option-remove|opt_aaaaaa').click();

    expect(b.items()[0].default).toEqual(['opt_bbbbbb']);
    expect(optionsOf(b.items()[0])).toEqual([{id: 'opt_bbbbbb', label: 'B'}]);
    expect(document.activeElement).toBe(b.control('q_cccccccc', 'option|opt_bbbbbb'));
    for (let round = 0; round < 10; round += 1) b.action('q_cccccccc', 'option-add').click();
    expect(optionsOf(b.items()[0]).map((option) => option.id)).not.toContain('opt_aaaaaa');
  });

  it('keeps the scale default choices in step while the scale is typed', () => {
    const b = mountBuilder({items: [shortText('q_ssssssss', 'Rate', {type: 'linear_scale', config: {min: 1, max: 10}, default: 8})]});
    b.action('q_ssssssss', 'toggle').click();
    const select = () => b.control<HTMLSelectElement>('q_ssssssss', 'default');
    b.control('q_ssssssss', 'config-max').focus();
    typeInto(b.control('q_ssssssss', 'config-max'), '5');
    expect([...select().options].map((option) => option.value)).toEqual(['', '1', '2', '3', '4', '5', '8']);
    expect([select().value, select().options[6].textContent]).toEqual(['8', '8 (outside the scale)']);
    expect(document.activeElement).toBe(b.control('q_ssssssss', 'config-max'));
  });

  it('keeps option ids when the question is duplicated', () => {
    const b = mountChoice();
    b.action('q_cccccccc', 'duplicate').click();
    const [original, copy] = b.items();
    expect(optionsOf(copy)).toEqual(optionsOf(original));
  });
});

describe('type settings rendered from the config spec', () => {
  const config = (b: ReturnType<typeof mountBuilder>) => b.items()[0].config as Record<string, unknown>;

  it('int, number, bool and select (numeric choices) inputs', () => {
    const b = mountBuilder({items: [shortText('q_nnnnnnnn', 'Score', {type: 'number', config: {}})]});
    b.action('q_nnnnnnnn', 'toggle').click();

    const min = b.control('q_nnnnnnnn', 'config-min');
    expect(min.type).toBe('number');
    typeInto(min, '2.5');
    typeInto(b.control('q_nnnnnnnn', 'config-max'), '10');
    choose(b.control('q_nnnnnnnn', 'config-integer_only'), true);
    expect(config(b)).toEqual({min: 2.5, max: 10, integer_only: true});
    typeInto(b.control('q_nnnnnnnn', 'config-min'), '');
    expect(config(b)).toEqual({max: 10, integer_only: true});

    choose(b.control<HTMLSelectElement>('q_nnnnnnnn', 'type'), 'linear_scale');
    expect(config(b)).toEqual({min: 1, max: 5});
    choose(b.control<HTMLSelectElement>('q_nnnnnnnn', 'config-min'), '0');
    expect(config(b).min).toBe(0);
    const scaleDefault = b.control<HTMLSelectElement>('q_nnnnnnnn', 'default');
    expect([...scaleDefault.options].map((option) => option.value)).toEqual(['', '0', '1', '2', '3', '4', '5']);
    choose(scaleDefault, '3');
    expect(b.items()[0].default).toBe(3);
  });

  it('text select with a null choice, domains list and file type checkboxes', () => {
    const b = mountBuilder({items: [shortText('q_tttttttt', 'Code')]});
    b.action('q_tttttttt', 'toggle').click();
    choose(b.control<HTMLSelectElement>('q_tttttttt', 'config-pattern'), 'digits');
    expect(config(b).pattern).toBe('digits');
    choose(b.control<HTMLSelectElement>('q_tttttttt', 'config-pattern'), '');
    expect(config(b).pattern).toBeNull();

    choose(b.control<HTMLSelectElement>('q_tttttttt', 'type'), 'email');
    typeInto(b.control<HTMLTextAreaElement>('q_tttttttt', 'config-allowed_domains'), 'UCMerced.edu, @example.org\nlab.ucmerced.edu.');
    expect(config(b).allowed_domains).toEqual(['ucmerced.edu', 'example.org', 'lab.ucmerced.edu']);

    choose(b.control<HTMLSelectElement>('q_tttttttt', 'type'), 'file_upload');
    expect(config(b).allowed_types).toEqual(['pdf', 'docx', 'png', 'jpeg']);
    choose(b.control('q_tttttttt', 'config-allowed_types-csv'), true);
    choose(b.control('q_tttttttt', 'config-allowed_types-docx'), false);
    expect(config(b).allowed_types).toEqual(['pdf', 'png', 'jpeg', 'csv']);
    for (const type of ['pdf', 'png', 'jpeg', 'csv']) choose(b.control('q_tttttttt', `config-allowed_types-${type}`), false);
    expect(config(b).allowed_types).toEqual([]);
    expect(b.card('q_tttttttt').querySelector('[data-df-errors-for]')?.textContent).toBe('Allowed file types: Allow at least one file type.');
  });

  it('date, time and datetime inputs and a textarea setting', () => {
    const b = mountBuilder({items: [shortText('q_dddddddd', 'When', {type: 'datetime', config: {}})]});
    b.action('q_dddddddd', 'toggle').click();
    const earliest = b.control('q_dddddddd', 'config-min_datetime');
    expect(earliest.type).toBe('datetime-local');
    typeInto(earliest, '2026-12-01T09:00');
    expect(config(b)).toEqual({min_datetime: '2026-12-01T09:00'});

    choose(b.control<HTMLSelectElement>('q_dddddddd', 'type'), 'time');
    expect(b.control('q_dddddddd', 'config-max_time').type).toBe('time');
    typeInto(b.control('q_dddddddd', 'default'), '13:30');
    expect(b.items()[0].default).toBe('13:30');

    choose(b.control<HTMLSelectElement>('q_dddddddd', 'type'), 'consent');
    const statement = b.control<HTMLTextAreaElement>('q_dddddddd', 'config-statement');
    expect(statement.tagName).toBe('TEXTAREA');
    typeInto(statement, 'I agree to the rules.');
    expect(config(b)).toEqual({statement: 'I agree to the rules.', link_url: '', link_label: ''});
  });

  it('source and verification settings for email', () => {
    const b = mountBuilder({accessMode: 'restricted', items: [shortText('q_eeeeeeee', 'Email', {type: 'email', config: {}})]});
    b.action('q_eeeeeeee', 'toggle').click();

    choose(b.control<HTMLSelectElement>('q_eeeeeeee', 'source'), 'member_profile');
    expect(b.control('q_eeeeeeee', 'placeholder')).toBeUndefined();
    choose(b.control('q_eeeeeeee', 'allow_inline_edit'), false);
    expect(b.control('q_eeeeeeee', 'accept_account_verified')).toBeUndefined();
    choose(b.control<HTMLSelectElement>('q_eeeeeeee', 'verification_mode'), 'required');
    choose(b.control('q_eeeeeeee', 'accept_account_verified'), false);

    expect(b.items()[0]).toMatchObject({source: 'member_profile', account: {profile_field: 'email', allow_inline_edit: false},
      verification: {mode: 'required', accept_account_verified: false}});
    expect(b.card('q_eeeeeeee').querySelector('[data-df-flags-for]')?.textContent).toBe('Member profile \u00b7 Verified');
    choose(b.control<HTMLSelectElement>('q_eeeeeeee', 'source'), 'user_input');
    expect(b.items()[0].account).toEqual({profile_field: null, allow_inline_edit: false});
  });
});
