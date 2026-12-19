import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';
import {options, question} from '../fixtures/formFixtures';
import {QuestionHarness} from '../fixtures/QuestionHarness';

const value = () => JSON.parse(screen.getByTestId('value').textContent ?? 'null');

describe('choice fields', () => {
  afterEach(cleanup);

  it('selects and clears a single choice', () => {
    render(<QuestionHarness item={question('q', 'single_choice', {label: 'Track', config: {options: options('Water', 'Energy')}})} />);
    expect(screen.getByRole('group', {name: 'Track'})).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Clear selection'})).toBeNull();
    fireEvent.click(screen.getByRole('radio', {name: 'Energy'}));
    expect(value()).toBe('o2');
    expect(screen.getByRole('radio', {name: 'Energy'})).toHaveAttribute('id', 't-q-1');
    fireEvent.click(screen.getByRole('button', {name: 'Clear selection'}));
    expect(value()).toBe('');
  });

  it('answers yes/no with booleans, cleared to no answer', () => {
    render(<QuestionHarness item={question('q', 'yes_no', {label: 'Attending'})} />);
    fireEvent.click(screen.getByRole('radio', {name: 'No'}));
    expect(value()).toBe(false);
    fireEvent.click(screen.getByRole('button', {name: 'Clear selection'}));
    expect(value()).toBeNull();
  });

  it('offers no clear button on required questions', () => {
    render(<QuestionHarness item={question('q', 'yes_no', {label: 'Attending', required: true})} />);
    fireEvent.click(screen.getByRole('radio', {name: 'Yes'}));
    expect(value()).toBe(true);
    expect(screen.queryByRole('button', {name: 'Clear selection'})).toBeNull();
  });

  it('rates from 1 to the configured maximum', () => {
    render(<QuestionHarness item={question('q', 'rating', {label: 'Rate', config: {max: 3}})} />);
    expect(screen.getAllByRole('radio')).toHaveLength(3);
    fireEvent.click(screen.getByRole('radio', {name: /^2\s*out of 3$/}));
    expect(value()).toBe(2);
  });

  it('shows linear scale end labels', () => {
    render(
      <QuestionHarness
        item={question('q', 'linear_scale', {label: 'Scale', config: {min: 0, max: 4, min_label: 'Low', max_label: 'High'}})}
      />,
    );
    expect(screen.getAllByRole('radio')).toHaveLength(5);
    expect(screen.getByText('Low')).toHaveClass('dynamic-form-scale-label');
    expect(screen.getByText('High')).toHaveAttribute('aria-hidden', 'true');
    // Screen readers hear the end labels with the first and last choices.
    expect(screen.getByRole('radio', {name: '2'})).toBeInTheDocument();
    expect(screen.getByRole('radio', {name: /^4\s*\(High\)$/})).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', {name: /^0\s*\(Low\)$/}));
    expect(value()).toBe(0);
  });

  it('toggles checkboxes in option order', () => {
    render(<QuestionHarness item={question('q', 'checkboxes', {label: 'Topics', config: {options: options('A', 'B', 'C')}, default: ['o3', 'x']})} />);
    expect(value()).toEqual(['o3']);
    fireEvent.click(screen.getByRole('checkbox', {name: 'A'}));
    expect(value()).toEqual(['o1', 'o3']);
    fireEvent.click(screen.getByRole('checkbox', {name: 'C'}));
    expect(value()).toEqual(['o1']);
  });

  it.each([
    [{min_selections: 2}, 'Select at least 2 options.'],
    [{max_selections: 1}, 'Select up to 1 option.'],
    [{min_selections: 1, max_selections: 2}, 'Select 1 to 2 options.'],
    [{min_selections: 2, max_selections: 2}, 'Select 2 options.'],
  ])('states the selection limits %o before any answer', (limits, hint) => {
    render(<QuestionHarness item={question('q', 'checkboxes', {label: 'Topics', config: {options: options('A', 'B', 'C'), ...limits}})} />);
    expect(screen.getByRole('checkbox', {name: 'A'})).toHaveAccessibleDescription(hint);
  });

  it('picks from a dropdown', () => {
    render(<QuestionHarness item={question('q', 'dropdown', {label: 'Year', config: {options: options('2026', '2027')}, default: 'o9'})} />);
    const select = screen.getByRole('combobox', {name: 'Year'});
    expect(select).toHaveValue('');
    expect(screen.getByRole('option', {name: 'Select an option'})).toBeInTheDocument();
    fireEvent.change(select, {target: {value: 'o2'}});
    expect(value()).toBe('o2');
  });

  it('asks for consent with the statement and a safe link to the terms', () => {
    render(
      <QuestionHarness
        item={question('q', 'consent', {
          label: 'Consent',
          required: true,
          config: {statement: 'I accept the rules.', link_url: 'https://example.org/terms', link_label: 'Rules'},
        })}
      />,
    );
    const box = screen.getByRole('checkbox', {name: 'I agree'});
    expect(box).toHaveAccessibleDescription('I accept the rules.');
    const link = screen.getByRole('link', {name: /Rules/});
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    fireEvent.click(box);
    expect(value()).toBe(true);
  });

  it.each(['javascript:alert(1)', 'mailto:a@b.c', '#top', 'ftp://x'])('does not link the terms at %s', (link_url) => {
    render(<QuestionHarness item={question('q', 'consent', {label: 'Consent', config: {link_url}})} />);
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('links site terms in a new tab', () => {
    render(<QuestionHarness item={question('q', 'consent', {label: 'Consent', config: {link_url: '/terms'}})} />);
    expect(screen.getByRole('link', {name: /Read the full terms/})).toHaveAttribute('rel', 'noopener');
  });
});
