// /schedule: full interactive event schedule with winners, expo, presentation
// tracks (desktop table + mobile cards), and embedded project grid search.
import {test, expect} from '../helpers/fixtures';
import {agendaItem, mockSchedule, schedulePayload, scheduleSection, scheduleSlot, scheduleTrack} from '../helpers';

test('renders event name, date, location, and description', {tag: '@core'}, async ({page}) => {
  await mockSchedule(page, schedulePayload());
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});
  // Once data loads the page title is the event name — the static
  // "Event Schedule" h1 only exists in the loading/error states.
  await expect(page.getByRole('heading', {name: 'E2E Showcase'})).toBeVisible();
  await expect(page.locator('.schedule-page-meta')).toHaveText('Friday, May 1, 2026 · E2E Hall');
  await expect(page.locator('.schedule-page')).toContainText('End-to-end showcase schedule.');
});

test('winners section renders when show_winners is true', async ({page}) => {
  const payload = schedulePayload({
    show_winners: true,
    grand_winners: [{section: 'CSE', winner: 'Team Helix', award: 'TriCal Software Award'}],
    sections: [
      scheduleSection({
        id: 'section-cse',
        code: 'CSE',
        label: 'CSE',
        tracks: [
          scheduleTrack({
            id: 'track-1',
            track_number: 1,
            topic: 'AI/ML',
            room: 'Room 101',
            winner: 'Team Helix',
            slots: [],
          }),
        ],
      }),
    ],
  });
  await mockSchedule(page, payload);
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});
  await expect(page.locator('.schedule-page-section-winners')).toBeVisible();
  await expect(page.locator('.schedule-winners-title')).toContainText('Winners!');
  await expect(page.locator('.schedule-page-section-winners')).toContainText('Team Helix');
  // The award's name comes from the sheet's Award: row, never from a hard-coded sponsor.
  await expect(page.locator('.schedule-grand-winner-label')).toHaveText('TriCal Software Award:');
});

test('expo agenda renders with items', async ({page}) => {
  const payload = schedulePayload({
    expo: {
      title: 'Expo',
      location: 'Lobby',
      items: [
        agendaItem({id: 'agenda-doors-open', time: '6:00 PM', title: 'Doors Open'}),
        agendaItem({id: 'agenda-expo-begins', time: '6:30 PM', title: 'Expo Begins'}),
      ],
    },
  });
  await mockSchedule(page, payload);
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});
  await expect(page.locator('.schedule-page-agenda-table')).toBeVisible();
  await expect(page.locator('.schedule-page-agenda-table')).toContainText('Doors Open');
});

test('presentation tracks render in desktop table', async ({page}) => {
  const payload = schedulePayload({
    sections: [
      scheduleSection({
        id: 'section-cse',
        code: 'CSE',
        label: 'CSE',
        tracks: [
          scheduleTrack({
            id: 'track-1',
            track_number: 1,
            topic: 'AI & Machine Learning',
            room: 'Room 101',
            winner: '',
            slots: [],
          }),
        ],
      }),
    ],
  });
  await mockSchedule(page, payload);
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});
  await expect(page.locator('.schedule-presentation-table')).toBeVisible();
  await expect(page.locator('.schedule-presentation-block')).toContainText('CSE');
  await expect(page.locator('.schedule-presentation-block')).toContainText('AI & Machine Learning');
});

test('mobile cards render in mobile viewport', async ({page}) => {
  const payload = schedulePayload({
    sections: [
      scheduleSection({
        id: 'section-cse',
        code: 'CSE',
        label: 'CSE',
        tracks: [
          scheduleTrack({
            id: 'track-1',
            track_number: 1,
            topic: 'AI & Machine Learning',
            room: 'Room 101',
            winner: '',
            slots: [],
          }),
        ],
      }),
    ],
  });
  await mockSchedule(page, payload);
  // Set a narrow viewport to trigger mobile card layout
  await page.setViewportSize({width: 390, height: 844});
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});
  await expect(page.locator('.schedule-page-mobile-grid')).toBeVisible();
  await expect(page.locator('.schedule-mobile-card')).toBeVisible();
});

test('click team button searches the project grid for that team', async ({page}) => {
  const base = schedulePayload();
  const helix = base.projects[0];
  const payload = schedulePayload({
    presentations_title: 'Presentations',
    sections: [
      scheduleSection({
        id: 'section-cse',
        code: 'CSE',
        label: 'CSE',
        max_order: 1,
        tracks: [
          scheduleTrack({
            id: 'track-1',
            track_number: 1,
            topic: 'AI/ML',
            room: 'Room 101',
            slots: [
              scheduleSlot({
                id: 'slot-1',
                order: 1,
                display_text: '7 Team Helix',
                team_number: helix.team_number,
                team_name: helix.team_name,
                project_title: helix.project_title,
                organization: helix.organization,
                project_id: helix.id,
              }),
            ],
          }),
        ],
      }),
    ],
    projects: [
      helix,
      {...helix, id: 'project-e2e-2', team_number: '12', team_name: 'Team Orbit', project_title: 'Orbital Debris Tracker'},
    ],
  });
  await mockSchedule(page, payload);
  await page.goto('/schedule', {waitUntil: 'domcontentloaded'});

  const projects = page.locator('#projects');
  await expect(projects.locator('.project-grid-count')).toContainText('2 projects');
  // Desktop renders the table, phones the cards; each holds the same team button.
  const teamButton = page.getByRole('button', {name: '7 Team Helix'}).filter({visible: true}).first();
  await teamButton.click();

  await expect(page).toHaveURL(/[?&]value=7(&|$)/);
  await expect(projects.getByRole('searchbox')).toHaveValue('7');
  await expect(projects.locator('.project-grid-count')).toContainText('1 of 2');
  await expect(projects.getByText('Orbital Debris Tracker', {exact: true})).toHaveCount(0);
});
