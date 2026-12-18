import {describe, expect, it} from 'vitest';
import {
  checkboxesError,
  choiceError,
  filesError,
  numberError,
  scaleError,
  temporalError,
} from '@/features/forms/components/state/rules/valueRules';
import {options, question} from '../../fixtures/formFixtures';

describe('value rules (mirroring the server)', () => {
  it('validates numbers, precision and limits', () => {
    const plain = question('q', 'number');
    expect(numberError(plain, '12.345')).toBeNull();
    expect(numberError(plain, '+1.5e3')).toBeNull();
    expect(numberError(plain, '1,000')).toBe('Enter a number.');
    expect(numberError(plain, '2e15')).toBe('Enter a number between -1,000,000,000,000,000 and 1,000,000,000,000,000.');
    expect(numberError(question('q', 'number', {config: {integer_only: true}}), '2.5')).toBe('Enter a whole number.');
    expect(numberError(question('q', 'number', {config: {integer_only: true}}), '2.0')).toBeNull();
    const cents = question('q', 'number', {config: {decimal_places: 2, min: 1, max: 10}});
    expect(numberError(cents, '1.250')).toBeNull();
    expect(numberError(cents, '1.255')).toBe('Use at most 2 decimal places.');
    expect(numberError(cents, '125e-2')).toBeNull();
    expect(numberError(cents, '1255e-3')).toBe('Use at most 2 decimal places.');
    expect(numberError(question('q', 'number', {config: {decimal_places: 0}}), '1.5')).toBe('Enter a whole number.');
    expect(numberError(cents, '0.5')).toBe('Enter a number greater than or equal to 1.');
    expect(numberError(cents, '11')).toBe('Enter a number less than or equal to 10.');
  });

  it('accepts only offered options', () => {
    const item = question('q', 'dropdown', {config: {options: options('A', 'B')}});
    expect(choiceError(item, 'o2')).toBeNull();
    expect(choiceError(item, 'o3')).toBe('Select one of the available options.');
  });

  it('checks checkbox selections', () => {
    const item = question('q', 'checkboxes', {config: {options: options('A', 'B', 'C'), min_selections: 2, max_selections: 2}});
    expect(checkboxesError(item, ['o1', 'o2'])).toBeNull();
    expect(checkboxesError(item, ['o1', 'o9'])).toBe('Select options from the list.');
    expect(checkboxesError(item, ['o1', 'o1'])).toBe('Each option can be selected only once.');
    expect(checkboxesError(item, ['o1'])).toBe('Select at least 2 options.');
    expect(checkboxesError(item, ['o1', 'o2', 'o3'])).toBe('Select no more than 2 options.');
    const single = question('q', 'checkboxes', {config: {options: options('A', 'B'), max_selections: 1}});
    expect(checkboxesError(single, ['o1', 'o2'])).toBe('Select only 1 option.');
  });

  it('checks ratings and scales', () => {
    expect(scaleError(question('q', 'rating'), 5)).toBeNull();
    expect(scaleError(question('q', 'rating', {config: {max: 3}}), 4)).toBe('Choose a rating from 1 to 3.');
    expect(scaleError(question('q', 'linear_scale', {config: {min: 0, max: 10}}), 0)).toBeNull();
    expect(scaleError(question('q', 'linear_scale'), 2.5)).toBe('Choose a value from 1 to 5.');
  });

  it('checks dates, times and date-times against their limits', () => {
    const date = question('q', 'date', {config: {min_date: '2027-01-01', max_date: '2027-12-31'}});
    expect(temporalError(date, '2027-02-28')).toBeNull();
    expect(temporalError(date, '2027-02-30')).toBe('Enter a valid date.');
    expect(temporalError(date, '2026-12-31')).toBe('Choose a date on or after 2027-01-01.');
    expect(temporalError(date, '2028-01-01')).toBe('Choose a date on or before 2027-12-31.');
    const time = question('q', 'time', {config: {min_time: '09:00'}});
    expect(temporalError(time, '09:30')).toBeNull();
    // The server stores minutes only: seconds are not an accepted answer.
    expect(temporalError(time, '09:30:15')).toBe('Enter a valid time.');
    expect(temporalError(time, '25:00')).toBe('Enter a valid time.');
    expect(temporalError(time, '08:59')).toBe('Choose a time on or after 09:00.');
    const datetime = question('q', 'datetime', {config: {max_datetime: '2027-01-01T12:00'}});
    expect(temporalError(datetime, '2027-01-01T11:00')).toBeNull();
    expect(temporalError(datetime, '2027-01-01T11:00:30')).toBe('Enter a valid date and time.');
    expect(temporalError(datetime, '2027-01-01')).toBe('Enter a valid date and time.');
    expect(temporalError(datetime, '2027-01-01T13:00')).toBe('Choose a date and time on or before 2027-01-01 12:00.');
  });

  it('limits the number of files', () => {
    expect(filesError(question('q', 'file_upload'), ['a'])).toBeNull();
    expect(filesError(question('q', 'file_upload'), ['a', 'b'])).toBe('Upload at most 1 file.');
    expect(filesError(question('q', 'file_upload', {config: {max_files: 2}}), ['a', 'b', 'c'])).toBe('Upload at most 2 files.');
  });
});
