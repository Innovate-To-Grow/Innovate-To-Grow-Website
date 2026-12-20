import type {FormQuestionItem} from '@/features/forms/api';
import {numberConfig, optionsOf, scaleBounds} from '../model/items';

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
// Minutes only, as the server stores them ("HH:MM"; time inputs trim seconds before they get here).
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
// Same shapes and limit as the server: plain decimals with an optional sign and exponent, |n| <= 1e15.
const NUMBER_RE = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?$/;
const NUMBER_LIMIT = 1e15;

/** Significant decimal places of a decimal string ("1.50" has 1, "15e-1" has 1). */
function decimalPlaces(value: string): number {
  const [mantissa, exponent = '0'] = value.toLowerCase().split('e');
  const fraction = (mantissa.split('.')[1] ?? '').replace(/0+$/, '');
  return Math.max(0, fraction.length - Number(exponent));
}

function precisionError(item: FormQuestionItem, value: string, number: number): string | null {
  if (item.config?.integer_only && !Number.isInteger(number)) return 'Enter a whole number.';
  const places = item.config?.decimal_places;
  if (typeof places !== 'number' || decimalPlaces(value) <= places) return null;
  return places === 0 ? 'Enter a whole number.' : `Use at most ${places} decimal places.`;
}

export function numberError(item: FormQuestionItem, raw: string): string | null {
  const value = raw.trim();
  if (!NUMBER_RE.test(value)) return 'Enter a number.';
  const number = Number(value);
  if (Math.abs(number) > NUMBER_LIMIT) {
    return 'Enter a number between -1,000,000,000,000,000 and 1,000,000,000,000,000.';
  }
  const precision = precisionError(item, value, number);
  if (precision) return precision;
  const min = numberConfig(item, 'min');
  const max = numberConfig(item, 'max');
  if (min !== null && number < min) return `Enter a number greater than or equal to ${min}.`;
  if (max !== null && number > max) return `Enter a number less than or equal to ${max}.`;
  return null;
}

export function choiceError(item: FormQuestionItem, value: string): string | null {
  return optionsOf(item).some((option) => option.id === value) ? null : 'Select one of the available options.';
}

export function checkboxesError(item: FormQuestionItem, value: string[]): string | null {
  const known = new Set(optionsOf(item).map((option) => option.id));
  if (value.some((id) => !known.has(id))) return 'Select options from the list.';
  if (new Set(value).size !== value.length) return 'Each option can be selected only once.';
  const min = item.config?.min_selections;
  const max = item.config?.max_selections;
  if (typeof min === 'number' && min > 0 && value.length < min) return `Select at least ${min} options.`;
  if (typeof max === 'number' && max > 0 && value.length > max) {
    return max > 1 ? `Select no more than ${max} options.` : 'Select only 1 option.';
  }
  return null;
}

export function scaleError(item: FormQuestionItem, value: number): string | null {
  const {min, max} = scaleBounds(item);
  if (Number.isInteger(value) && value >= min && value <= max) return null;
  return item.type === 'rating' ? `Choose a rating from 1 to ${max}.` : `Choose a value from ${min} to ${max}.`;
}

function isRealDate(value: string): boolean {
  if (!DATE_RE.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}

function boundsError(value: string, min: unknown, max: unknown, noun: string): string | null {
  if (typeof min === 'string' && min && value < min) return `Choose ${noun} on or after ${min.replace('T', ' ')}.`;
  if (typeof max === 'string' && max && value > max) return `Choose ${noun} on or before ${max.replace('T', ' ')}.`;
  return null;
}

/** Date ("YYYY-MM-DD"), time ("HH:MM") and date-time ("YYYY-MM-DDTHH:MM") answers and their limits. */
export function temporalError(item: FormQuestionItem, raw: string): string | null {
  const value = raw.trim();
  const config = item.config ?? {};
  if (item.type === 'date') {
    if (!isRealDate(value)) return 'Enter a valid date.';
    return boundsError(value, config.min_date, config.max_date, 'a date');
  }
  if (item.type === 'time') {
    if (!TIME_RE.test(value)) return 'Enter a valid time.';
    return boundsError(value, config.min_time, config.max_time, 'a time');
  }
  const [datePart, timePart = ''] = value.split('T');
  if (!isRealDate(datePart) || !TIME_RE.test(timePart)) return 'Enter a valid date and time.';
  return boundsError(value, config.min_datetime, config.max_datetime, 'a date and time');
}

export function filesError(item: FormQuestionItem, value: string[]): string | null {
  const max = typeof item.config?.max_files === 'number' ? item.config.max_files : 1;
  return value.length > max ? `Upload at most ${max} ${max === 1 ? 'file' : 'files'}.` : null;
}
