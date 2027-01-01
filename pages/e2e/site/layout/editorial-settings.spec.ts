import {test, expect} from '../../helpers/fixtures';
import {seedAuthenticatedSession} from '../../helpers/auth';
import {newsList, schedulePayload} from '../../helpers/factoriesContent';
import {shellSite} from '../../helpers/shell';
import {mockNews} from '../../mocks/content';
import {mockSchedule} from '../../mocks/events';
import {item} from './headerScrollFixtures';

test('an older layout keeps the main menu and the address column together', {tag: '@core'}, async ({page}) => {
  await mockNews(page);
  await page.route('**/layout/', route => route.fulfill({json: {
    menus: [
      {id: 'first', name: 'alumni-footer', display_name: 'Alumni', items: [item('Alumni links', '/alumni')]},
      {id: 'second', name: 'main-nav', display_name: 'Main', items: [item('Student news', '/news')]},
    ],
    header_links: [],
    footer: {content: {
      columns: [{title: 'Resources'}, {title: 'Contact office'}],
      social_links: [{aria_label: 'Network', href: 'https://example.org/', icon_class: ''}],
    }},
  }}));
  await page.goto('/news');
  const address = page.locator('.footer-column').last();
  await expect(address.getByText('Contact office')).toHaveClass(/sr-only/);
  await expect(address.getByRole('link', {name: 'Network'})).toBeVisible();
  const header = page.locator('#menu-root');
  const toggle = header.getByRole('button', {name: 'Toggle menu'});
  if (await toggle.isVisible()) await toggle.click();
  await expect(header.getByRole('link', {name: 'Student news'})).toBeVisible();
  await expect(header.getByRole('link', {name: 'Alumni links'})).toHaveCount(0);
});

test('the selected menu and edited copy survive cached navigation without restoring deleted links', async ({page}) => {
  await mockNews(page);
  await page.route('**/layout/', route => route.fulfill({json: {
    site: {
      ...shellSite, site_name: 'Campus Lab', organization_name: 'Community College',
      organization_url: 'https://college.example.org/', show_header_date: false,
      app_pages: {'/news': {title: 'Press room', intro: 'Stories from campus.', meta_description: 'Campus news'}},
    },
    header_menu_id: 'second', header_links: [],
    menus: [
      {id: 'first', name: 'main', items: [item('Unused', '/unused')]},
      {id: 'second', name: 'student-program', items: [item('Press', '/news')]},
    ],
    footer: {content: {
      columns: [{title: 'Connect', show_social_links: true}, {title: 'Resources'}],
      social_links: [{aria_label: 'Network', href: 'https://example.org/', icon_class: ''}],
      copyright: '© {year} Campus Lab',
    }},
  }}));
  await page.goto('/news');
  await expect(page.getByRole('heading', {name: 'Press room'})).toBeVisible();
  const cached = await page.evaluate(() => JSON.parse(sessionStorage.getItem('itg-layout-v4') ?? 'null'));
  expect(cached.data).toMatchObject({header_menu_id: 'second', header_links: []});
  // A second successful response would hide a broken cache read.
  await page.route('**/layout/', route => route.abort());
  await page.reload();
  await expect(page).toHaveTitle('Press room | Campus Lab');
  await expect(page.locator('meta[name=description]')).toHaveAttribute('content', 'Campus news');
  await expect(page.getByText('Stories from campus.')).toBeVisible();
  await expect(page.locator('.site-header-bar .ucm-wordmark')).toHaveAttribute('href', 'https://college.example.org/');
  await expect(page.locator('.site-header-links, .site-header-date')).toHaveCount(0);
  await expect(page.getByRole('link', {name: 'Press', exact: true})).toBeVisible();
  await expect(page.getByRole('link', {name: 'Unused'})).toHaveCount(0);
  await expect(page.locator('.footer-column').first().getByRole('link', {name: 'Network'})).toBeVisible();
  await expect(page.locator('.footer-column').last().getByText('Resources')).toBeVisible();
  await page.getByRole('button', {name: 'Open chat assistant'}).click();
  await expect(page.getByRole('heading', {name: 'Ask Campus Lab'})).toBeVisible();
  await expect(page.locator('.footer-meta-copyright')).toHaveText(`© ${new Date().getFullYear()} Campus Lab`);
  await page.goto('/news/news-e2e-1');
  await expect(page.getByRole('link', {name: 'Back to Press room'})).toHaveAttribute('href', '/news');
});

test('each interactive page shows its own instructions and empty messages', async ({page}) => {
  await seedAuthenticatedSession(page);
  await mockNews(page, {list: newsList({count: 0})});
  await mockSchedule(page, schedulePayload({projects: []}));
  const common = {intro: '', meta_description: ''};
  await page.route('**/layout/', route => route.fulfill({json: {
    site: {
      ...shellSite,
      app_pages: {
        '/news': {...common, title: 'Newsroom', empty_message: 'More stories next week.'},
        '/event-registration': {...common, title: 'Join us', empty_message: 'Registration opens in March.'},
        '/subscribe': {
          ...common, title: 'Updates', section_intro: 'Choose your channels.', section_note: 'Event updates are separate.',
        },
        '/schedule': {
          ...common, title: 'Agenda', section_heading: 'Demos', section_intro: 'Choose a team to learn more.',
          empty_message: 'Teams will be posted shortly.',
        },
        '/current-projects': {
          ...common, title: 'Design studio', empty_heading: 'Coming soon', empty_message: 'Watch for the new catalog.',
        },
        '/past-projects': {...common, title: 'Showcase history'},
      },
    },
    menus: [], header_links: [], footer: null,
  }}));
  await page.goto('/news');
  await expect(page.getByText('More stories next week.')).toBeVisible();
  await page.goto('/membership/events');
  await expect(page.getByRole('alert')).toHaveText('Registration opens in March.');
  await page.goto('/subscribe');
  await expect(page.getByText('Choose your channels.')).toBeVisible();
  await expect(page.getByText('Event updates are separate.')).toBeVisible();
  await page.goto('/schedule');
  await expect(page.getByRole('heading', {name: 'Demos'})).toBeVisible();
  await expect(page.getByText('Choose a team to learn more.')).toBeVisible();
  await expect(page.getByText('Teams will be posted shortly.')).toBeVisible();
  await page.goto('/current-projects');
  await expect(page.getByRole('heading', {name: 'Coming soon'})).toBeVisible();
  await expect(page.getByText('Watch for the new catalog.')).toBeVisible();
  await expect(page.getByRole('link', {name: 'Search Showcase history'})).toHaveAttribute('href', '/past-projects');
});
