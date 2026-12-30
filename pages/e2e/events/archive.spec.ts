// /events/:eventSlug: past event archive. Event slugs are configured server-side
// so unknown slugs show the "Event Not Found" state.
import {shellSite} from '../helpers/shell';
import {test, expect} from '../helpers/fixtures';

test('event archive shows Event Not Found for an unknown slug', async ({page}) => {
  await page.goto('/events/not-a-real-slug', {waitUntil: 'domcontentloaded'});
  await expect(page.getByRole('heading', {name: 'Event Not Found'})).toBeVisible();
  await expect(page.getByRole('link', {name: 'View all past events'})).toBeVisible();
});

test('a new archive uses the published CMS heading, return page and class schedule', async ({page}) => {
  await page.route('**/layout/', route => route.fulfill({json: {
    site: {...shellSite, event_archive_index: {route: '/showcases', title: 'Showcases'}}, menus: [], footer: null,
  }}));
  await page.route('**/cms/event-archives/2031-spring/', route => route.fulfill({json: {
    year: 2031, season: 1, title: 'Student fair', schedule_heading: 'Talks', projects_heading: 'Participating teams',
    classes: [{code: 'LAB', label: 'Lab presentations', start_time: '1:00', slot_minutes: 25,
      order_count: 2, track_labels: ['Robotics']}],
  }}));
  await page.route('**/projects/archive/**', route => route.fulfill({json: {results: [], count: 0, next: null}}));
  await page.goto('/events/2031-spring');
  await expect(page.getByRole('heading', {name: 'Student fair'})).toBeVisible();
  await expect(page.getByRole('heading', {name: 'Talks'})).toBeVisible();
  await expect(page.getByText('Robotics', {exact: true})).toBeVisible();
  await expect(page.getByText('1:25', {exact: true})).toBeVisible();
  await expect(page.getByRole('link', {name: 'Back to Showcases'})).toHaveAttribute('href', '/showcases');
  await expect(page.getByRole('heading', {name: 'Participating teams'})).toBeVisible();
});
