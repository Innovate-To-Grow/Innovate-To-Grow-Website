import {describe, expect, expectTypeOf, it} from 'vitest';
import type {EventSchedulePayload, ScheduleSlot} from '@/features/events/api';

describe('schedule payload types match the API', () => {
  it('declares only the event keys the API sends and the slot is_presenting flag', () => {
    expectTypeOf<keyof EventSchedulePayload['event']>().toEqualTypeOf<'id' | 'name'>();
    expectTypeOf<ScheduleSlot['is_presenting']>().toEqualTypeOf<boolean | null>();
    expect(true).toBe(true);
  });
});
