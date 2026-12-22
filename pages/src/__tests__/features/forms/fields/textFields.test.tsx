import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';
import {question} from '../fixtures/formFixtures';
import {QuestionHarness} from '../fixtures/QuestionHarness';

const value = () => JSON.parse(screen.getByTestId('value').textContent ?? 'null');

describe('text-like fields', () => {
  afterEach(cleanup);

  it.each([
    ['short_text', 'text', null, '300'],
    ['first_name', 'text', 'given-name', '150'],
    ['middle_name', 'text', 'additional-name', null],
    ['last_name', 'text', 'family-name', null],
    ['organization', 'text', 'organization', null],
    ['job_title', 'text', 'organization-title', null],
    ['email', 'email', 'email', '254'],
    ['phone', 'tel', 'tel-national', null],
    ['url', 'url', 'url', '2000'],
    ['number', 'text', null, null],
    ['date', 'date', null, null],
    ['time', 'time', null, null],
  ] as const)('renders %s as an input of type %s', (type, inputType, autoComplete, maxLength) => {
    render(<QuestionHarness item={question('q', type, {label: 'Answer', placeholder: 'Type here', required: true})} />);
    const input = screen.getByLabelText(/Answer/);
    expect(input).toHaveAttribute('type', inputType);
    expect(input).toHaveAttribute('id', 't-q');
    expect(input).toBeRequired();
    expect(input).toHaveAttribute('placeholder', 'Type here');
    if (autoComplete) expect(input).toHaveAttribute('autocomplete', autoComplete);
    if (maxLength) expect(input).toHaveAttribute('maxlength', maxLength);
    fireEvent.change(input, {target: {value: type === 'date' ? '2027-01-02' : type === 'time' ? '09:30' : 'abc'}});
    expect(value()).not.toBe('');
  });

  it('marks required questions visually and describes errors and help', () => {
    render(
      <QuestionHarness
        item={question('q', 'short_text', {label: 'Title', required: true, help_text: 'Short please.'})}
        errors={['This question is required.']}
      />,
    );
    const input = screen.getByLabelText(/Title/);
    expect(screen.getByText('*')).toHaveAttribute('aria-hidden', 'true');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAttribute('aria-describedby', 't-q-help t-q-error');
    expect(input).toHaveAccessibleDescription('Short please. This question is required.');
  });

  it('uses a textarea for paragraphs', () => {
    render(<QuestionHarness item={question('q', 'paragraph', {label: 'Story', config: {max_length: 40}})} />);
    const textarea = screen.getByLabelText('Story');
    expect(textarea.tagName).toBe('TEXTAREA');
    expect(textarea).toHaveAttribute('maxlength', '40');
    fireEvent.change(textarea, {target: {value: 'Line 1\nLine 2'}});
    expect(value()).toBe('Line 1\nLine 2');
  });

  it('keeps date-time answers to the minute and passes limits to the browser', () => {
    render(
      <QuestionHarness
        item={question('q', 'datetime', {label: 'When', config: {min_datetime: '2027-01-01T09:00', max_datetime: ''}})}
      />,
    );
    const input = screen.getByLabelText('When');
    expect(input).toHaveAttribute('type', 'datetime-local');
    expect(input).toHaveAttribute('min', '2027-01-01T09:00');
    expect(input).not.toHaveAttribute('max');
    fireEvent.change(input, {target: {value: '2027-01-02T10:30'}});
    expect(value()).toBe('2027-01-02T10:30');
  });

  it('keeps time answers to the minute', () => {
    render(<QuestionHarness item={question('q', 'time', {label: 'Start'})} />);
    fireEvent.change(screen.getByLabelText('Start'), {target: {value: '09:30:15'}});
    expect(value()).toBe('09:30');
  });

  it('starts from a configured default and decimal number defaults', () => {
    render(<QuestionHarness item={question('q', 'number', {label: 'Count', default: 3})} />);
    expect(screen.getByLabelText('Count')).toHaveValue('3');
    expect(screen.getByLabelText('Count')).toHaveAttribute('inputmode', 'decimal');
  });

  it('asks for a structured full name with an optional middle name', () => {
    render(<QuestionHarness item={question('q', 'full_name', {label: 'Name', required: true})} />);
    expect(screen.getByRole('group', {name: /^Name\s*\(required\)$/})).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/First name/), {target: {value: 'Ada'}});
    fireEvent.change(screen.getByLabelText(/Middle name/), {target: {value: 'King'}});
    fireEvent.change(screen.getByLabelText(/Last name/), {target: {value: 'Lovelace'}});
    expect(value()).toEqual({first: 'Ada', middle: 'King', last: 'Lovelace'});
  });

  it('leaves out the middle name when the form does not ask for it', () => {
    render(<QuestionHarness item={question('q', 'full_name', {label: 'Name', config: {show_middle: false}})} />);
    expect(screen.queryByLabelText(/Middle name/)).toBeNull();
    expect(screen.getByLabelText(/First name/)).toHaveAttribute('autocomplete', 'given-name');
  });
});
