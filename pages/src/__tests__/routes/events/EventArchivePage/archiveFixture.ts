import type {EventArchiveResponse} from '@/features/cms/api';

export const archive: EventArchiveResponse = {
  year: 2025, season: 2, title: 'Fall exhibition',
  schedule_heading: 'Talks', projects_heading: 'Team directory',
  classes: [{
    code: 'CAP', label: 'Engineering Capstone', start_time: '1:00', slot_minutes: 30,
    order_count: 6, track_labels: ['AgTech', 'FoodTech'],
  }],
};
