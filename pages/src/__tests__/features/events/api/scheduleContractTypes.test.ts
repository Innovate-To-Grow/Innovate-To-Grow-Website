import {describe, expect, expectTypeOf, it} from 'vitest';
import type {EventSchedulePayload, ScheduleSlot} from '@/features/events/api';

describe('schedule payload types match the API', () => {
  it('requires only the event keys the API sends and declares the slot is_presenting flag', () => {
    expectTypeOf<EventSchedulePayload['event']>().toEqualTypeOf<{
      id: string;
      name: string;
      date?: string;
      location?: string;
      description?: string;
    }>();
    expectTypeOf<ScheduleSlot['is_presenting']>().toEqualTypeOf<boolean | null>();
    expect(true).toBe(true);
  });
});
