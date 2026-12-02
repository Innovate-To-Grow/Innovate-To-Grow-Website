import type {
  PastProjectAISearchResponse,
  ProjectDetail,
  ProjectTableRow,
} from '../../src/features/projects/api';
import type {
  ScheduleAgendaItem,
  ScheduleSection,
  ScheduleSlot,
  ScheduleTrack,
} from '../../src/features/events/api/types';

// Project ids are UUIDs: the project page treats anything else in its URL as no project at all.
const E2E_PROJECT_IDS = ['e2e00000-0000-4000-8000-000000000001', 'e2e00000-0000-4000-8000-000000000002'] as const;

export function pastProjectRows(): ProjectTableRow[] {
  return [
    {
      id: E2E_PROJECT_IDS[0],
      semester_label: '2025 Fall',
      class_code: 'CSE 120',
      team_number: '7',
      team_name: 'Team Helix',
      project_title: 'Adaptive Irrigation Dashboard',
      organization: 'Acme Corp',
      industry: 'Agriculture',
      abstract: 'A dashboard that optimizes irrigation schedules.',
      student_names: 'Ada Lovelace, Alan Turing',
      is_presenting: true,
      track: 1,
      presentation_order: 3,
    },
    {
      id: E2E_PROJECT_IDS[1],
      semester_label: '2025 Spring',
      class_code: 'ME 140',
      team_number: '2',
      team_name: 'Team Vortex',
      project_title: 'Low-Cost Wind Turbine',
      organization: 'Globex',
      industry: 'Energy',
      abstract: 'A low-cost residential wind turbine prototype.',
      student_names: 'Grace Hopper, Edsger Dijkstra',
      is_presenting: false,
      track: null,
      presentation_order: null,
    },
  ];
}

// CurrentProject ids: /projects/all/ lists the active schedule's teams by them, and /projects/<id>/ answers for them.
const E2E_CURRENT_PROJECT_IDS = ['e2e00000-0000-4000-8000-0000000000c1', 'e2e00000-0000-4000-8000-0000000000c2'] as const;

/**
 * What `/projects/all/` lists (mockAllProjects), in its order: the active schedule's teams first, in team order (one
 * the schedule only lists, with the sheet's placeholder team name and abstract as stored, then a presenting one),
 * then the archive (pastProjectRows).
 */
export function allProjectRows(): ProjectTableRow[] {
  return [
    {
      id: E2E_CURRENT_PROJECT_IDS[0],
      semester_label: '2026-2 Fall',
      class_code: 'CAP',
      team_number: '102',
      team_name: 'CAP-102',
      project_title: 'Packing Line Sorter',
      organization: 'Valley Foods',
      industry: 'Food Processing',
      abstract: 'Abstract-102',
      student_names: 'Mary Jackson',
      is_presenting: false,
      track: null,
      presentation_order: null,
      catalog: 'current',
    },
    {
      id: E2E_CURRENT_PROJECT_IDS[1],
      semester_label: '2026-2 Fall',
      class_code: 'CAP',
      team_number: '201',
      team_name: 'Team Kestrel',
      project_title: 'Orchard Soil Moisture Network',
      organization: 'UC Merced Farm',
      industry: 'Agriculture',
      abstract: 'Wireless probes that report soil moisture across the campus almond groves.',
      student_names: 'Katherine Johnson, Dorothy Vaughan',
      is_presenting: true,
      track: 1,
      presentation_order: 1,
      catalog: 'current',
    },
    ...pastProjectRows(),
  ];
}

export function projectDetail(overrides: Partial<ProjectDetail> = {}): ProjectDetail {
  return {
    id: E2E_PROJECT_IDS[0],
    project_title: 'Adaptive Irrigation Dashboard',
    team_name: 'Team Helix',
    team_number: '7',
    organization: 'Acme Corp',
    industry: 'Agriculture',
    abstract: 'A dashboard that optimizes irrigation schedules using live sensor data.',
    student_names: 'Ada Lovelace, Alan Turing',
    class_code: 'CSE 120',
    track: 1,
    presentation_order: 3,
    semester_label: '2025 Fall',
    ...overrides,
  };
}

// -- AI search -----------------------------------------------------------

export function aiSearchResponse(
  overrides: Partial<PastProjectAISearchResponse> = {},
): PastProjectAISearchResponse {
  return {
    available: true,
    query: 'irrigation',
    results: [pastProjectRows()[0]],
    usage: {inputTokens: 100, outputTokens: 50, totalTokens: 150},
    ...overrides,
  };
}

// Contract-complete builders for the /event/schedule/ payload's nested objects.
// Each returns the full shape the backend serializes (src/apps/event/serializers/schedule.py),
// so a mock cannot silently drift from the API: a missing or renamed field is a type error
// under `npx tsc -p tsconfig.e2e.json`.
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
    is_presenting: null,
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
