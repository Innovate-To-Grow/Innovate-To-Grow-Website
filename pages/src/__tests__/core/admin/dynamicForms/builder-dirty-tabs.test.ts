/// <reference types="node" />
// Dynamic form builder: the unsaved-changes guard (builder edits and Django settings inputs) and the page tabs.

import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {mountBuilder, press, shortText, typeInto, unmountBuilder} from '@/__tests__/core/admin/dynamicForms/harness';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  unmountBuilder();
  vi.useRealTimers();
});

const leaving = () => {
  const event = new Event('beforeunload', {cancelable: true});
  window.dispatchEvent(event);
  return event.defaultPrevented;
};
const indicator = () => document.querySelector('[data-df-dirty-indicator]')?.textContent;

describe('unsaved changes guard', () => {
  it('guards builder edits until they are undone', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Title')]});
    expect(leaving()).toBe(false);
    expect(indicator()).toBe('');

    b.action('q_aaaaaaaa', 'toggle').click();
    expect(leaving()).toBe(false);
    typeInto(b.control('q_aaaaaaaa', 'label'), 'Title!');
    expect(leaving()).toBe(true);
    expect(indicator()).toBe('Unsaved changes');
    expect(b.ns.dirty.isDirty(b.ns.instance)).toBe(true);

    typeInto(b.control('q_aaaaaaaa', 'label'), 'Title');
    expect(leaving()).toBe(false);
    expect(indicator()).toBe('');
  });

  it('serializes every change into the schema textarea that the form posts', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Title')]});
    const before = b.textarea.value;
    b.action('q_aaaaaaaa', 'duplicate').click();
    expect(b.textarea.value).not.toBe(before);
    expect(JSON.parse(b.textarea.value)).toEqual({items: b.items()});
    expect(new FormData(b.form).get('draft_schema')).toBe(b.textarea.value);
    expect([...new FormData(b.form).keys()]).toEqual(
      ['csrfmiddlewaretoken', 'title', 'description', 'access_mode', 'draft_schema', 'draft_settings', 'draft_revision']);
  });

  it('also guards changes to the Django settings inputs', () => {
    mountBuilder();
    const title = document.getElementById('id_title') as HTMLInputElement;

    typeInto(title, 'Renamed');
    expect(leaving()).toBe(true);
    typeInto(title, 'Project Proposal');
    expect(leaving()).toBe(false);
  });

  it('lets the page go once the admin form is submitted, unless the submit is cancelled', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Title')]});
    b.action('q_aaaaaaaa', 'duplicate').click();

    const cancel = (event: Event) => event.preventDefault();
    b.form.addEventListener('submit', cancel);
    b.form.dispatchEvent(new Event('submit', {cancelable: true}));
    expect(leaving()).toBe(false);
    vi.advanceTimersByTime(0);
    expect(leaving()).toBe(true);

    b.form.removeEventListener('submit', cancel);
    b.form.dispatchEvent(new Event('submit', {cancelable: true}));
    vi.advanceTimersByTime(0);
    expect(leaving()).toBe(false);
  });

  it('keeps a re-rendered failed save guarded until it is submitted again', () => {
    const b = mountBuilder({config: {unsaved: true}, items: [shortText('q_aaaaaaaa', 'Title')]});
    expect(leaving()).toBe(true);
    expect(indicator()).toBe('Unsaved changes');
    b.form.dispatchEvent(new Event('submit', {cancelable: true}));
    vi.advanceTimersByTime(0);
    expect(leaving()).toBe(false);
  });

  it('removes its listeners when destroyed', () => {
    const b = mountBuilder({items: [shortText('q_aaaaaaaa', 'Title')]});
    b.action('q_aaaaaaaa', 'duplicate').click();
    b.ns.destroy();
    expect(leaving()).toBe(false);
  });
});

describe('tabs', () => {
  const tab = (name: string) => document.querySelector(`[data-df-tab="${name}"]`) as HTMLButtonElement;
  const panel = (name: string) => document.querySelector(`[data-df-panel="${name}"]`) as HTMLElement;
  const visible = () => ['questions', 'settings', 'responses', 'preview'].filter((name) => !panel(name).hidden);

  it('applies the ARIA tabs pattern and starts on the first tab', () => {
    mountBuilder();
    expect(document.querySelector('.df-tabs')?.getAttribute('role')).toBe('tablist');
    expect(tab('settings').getAttribute('role')).toBe('tab');
    expect(tab('settings').getAttribute('type')).toBe('button');
    expect(tab('settings').getAttribute('aria-controls')).toBe(panel('settings').id);
    expect(panel('settings').getAttribute('role')).toBe('tabpanel');
    expect(panel('settings').getAttribute('aria-labelledby')).toBe(tab('settings').id);
    expect(visible()).toEqual(['questions']);
    expect([tab('questions').tabIndex, tab('settings').tabIndex]).toEqual([0, -1]);
    expect(window.location.hash).toBe('');
  });

  it('switches on click, remembers the tab in the hash and announces df:tabchange', () => {
    mountBuilder();
    const changes: string[] = [];
    document.addEventListener('df:tabchange', (event) => changes.push((event as CustomEvent).detail.tab));

    tab('settings').click();

    expect(visible()).toEqual(['settings']);
    expect(tab('settings').getAttribute('aria-selected')).toBe('true');
    expect(tab('questions').getAttribute('aria-selected')).toBe('false');
    expect(window.location.hash).toBe('#df-tab-settings');
    expect(changes).toEqual(['settings']);
  });

  it('moves with arrow, Home and End keys', () => {
    mountBuilder();
    press(tab('questions'), 'ArrowLeft');
    expect(document.activeElement).toBe(tab('preview'));
    expect(visible()).toEqual(['preview']);
    press(tab('preview'), 'Home');
    expect(visible()).toEqual(['questions']);
    press(tab('questions'), 'ArrowRight');
    expect(document.activeElement).toBe(tab('settings'));
    press(tab('settings'), 'End');
    expect(visible()).toEqual(['preview']);
  });

  it('opens the tab named in the hash and follows hash changes', () => {
    mountBuilder({hash: '#df-tab-responses'});
    expect(visible()).toEqual(['responses']);

    window.history.replaceState(null, '', '#df-tab-settings');
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(visible()).toEqual(['settings']);
  });

  it('opens (and marks) the tab holding Django field errors instead of the hash tab', () => {
    mountBuilder({settingsError: true, hash: '#df-tab-preview'});
    expect(visible()).toEqual(['settings']);
    expect(window.location.hash).toBe('#df-tab-settings');
    expect(tab('settings').classList.contains('df-tab-error')).toBe(true);
    expect(tab('settings').querySelector('.df-visually-hidden')?.textContent).toBe(' (has errors)');
    expect(tab('questions').classList.contains('df-tab-error')).toBe(false);
  });

  it('remembers the tab of this page when the URL loses its hash (the admin form posts without it)', () => {
    const b = mountBuilder();
    tab('responses').click();
    const reload = (path: string) => {
      window.history.replaceState(null, '', path);
      document.querySelectorAll('[data-df-tab]').forEach((button) => button.removeAttribute('aria-selected'));
      b.ns.init();
    };
    reload('/admin/dynamic_forms/dynamicform/1/change/');
    expect(visible()).toEqual(['responses']);
    reload('/admin/dynamic_forms/dynamicform/2/change/');
    expect(visible()).toEqual(['questions']);
  });
});
