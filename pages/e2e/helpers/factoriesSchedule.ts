// Contract-complete builders for the /event/schedule/ payload's nested objects.
// Each returns the full shape the backend serializes (src/apps/event/serializers/schedule.py),
// so a mock cannot silently drift from the API: a missing or renamed field is a type error
// under `npx tsc -p tsconfig.e2e.json`.
import type {
  ScheduleAgendaItem,
  ScheduleSection,
  ScheduleSlot,
  ScheduleTrack,
} from '../../src/features/events/api/types';

export function scheduleSlot(overrides: Partial<ScheduleSlot> = {}): ScheduleSlot {
  return {
    id: 'slot-e2e',
    order: 1,
    is_break: false,
    display_text: '',
    team_number: '',
    team_name: '',
    project_title: '',
    organization: '',
    industry: '',
    abstract: '',
    student_names: '',
    tooltip: '',
    project_id: null,
    ...overrides,
  };
}

export function scheduleTrack(overrides: Partial<ScheduleTrack> = {}): ScheduleTrack {
  return {
    id: 'track-e2e',
    track_number: 1,
    label: '',
    room: '',
    zoom_link: '',
    topic: '',
    winner: '',
    display_order: 0,
    slots: [],
    ...overrides,
  };
}

export function scheduleSection(overrides: Partial<ScheduleSection> = {}): ScheduleSection {
  return {
    id: 'section-e2e',
    code: 'CSE',
    label: 'CSE',
    display_order: 0,
    start_time: '13:00',
    slot_minutes: 20,
    accent_color: '',
    max_order: 0,
    tracks: [],
    ...overrides,
  };
}

export function agendaItem(overrides: Partial<ScheduleAgendaItem> = {}): ScheduleAgendaItem {
  return {id: 'agenda-e2e', time: '', title: '', location: '', ...overrides};
}
