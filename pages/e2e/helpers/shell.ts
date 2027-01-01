import type {Page} from '@playwright/test';

export const shellSite = {
  site_name: 'Innovate to Grow',
  site_short_name: 'I2G',
  privacy_route: '/privacy',
  organization_privacy_url: 'https://www.ucmerced.edu/privacy-statement',
  organization_name: 'UC Merced',
  organization_url: 'https://www.ucmerced.edu',
  meta_description: '',
  organization_logo_url: '',
  site_logo_url: '',
  compact_logo_url: '',
  site_icon_url: '',
  show_header_date: true,
  event_archive_index: null,
  app_pages: {
    '/news': {title: 'News', intro: '', meta_description: ''},
    '/event-registration': {title: 'Event Registration', intro: '', meta_description: ''},
    '/schedule': {title: 'Event Schedule', intro: '', meta_description: ''},
    '/past-projects': {title: 'Past Projects', intro: '', meta_description: ''},
    '/subscribe': {
      title: 'Subscriptions', intro: '', meta_description: '',
      section_intro: 'Manage your email and text message subscription preferences below.',
      section_note: '',
    },
    '/current-projects': {
      title: 'Current Projects', intro: '', meta_description: '',
      empty_heading: 'No current projects yet',
      empty_message: "This semester's projects appear here once the schedule is published. Older projects are in Past Projects.",
    },
    '/presenting-teams': {
      title: 'Presenting Teams', intro: '', meta_description: '',
      empty_heading: 'No presenting teams yet',
      empty_message: "Teams appear here once this semester's showcase schedule is published. Older projects are in Past Projects.",
    },
    '/all-projects': {
      title: 'All Projects',
      intro: "Search this semester's teams and the archive.",
      meta_description: '',
    },
  },
};

export const shellHeaderLinks = ['Directory', 'Apply', 'Give'].map(label => ({
  id: label, label, url: `https://example.edu/${label.toLowerCase()}`, open_in_new_tab: true,
}));

/**
 * Neutralizes the third-party + infrastructure noise the app fires on every
 * load so mocked specs are deterministic and never depend on external CDNs or
 * a live backend for the app shell. Reused by every mocked spec (applied
 * automatically via the `test` fixture in `../fixtures`).
 */
export async function mockHealthyAppShell(page: Page) {
  await page.route('https://cdn.userway.org/**', async (route) => {
    await route.fulfill({status: 204});
  });

  await page.route('https://api.userway.org/**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: '{}',
    });
  });

  await page.route('**/siteanalyze_8343.js', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/javascript',
      body: '',
    });
  });

  await page.route('**/static/vendor/font-awesome/**/*.css', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/css',
      body: '',
    });
  });

  await page.route('**/health/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        status: 'ok',
        database: 'ok',
        maintenance: false,
        maintenance_message: '',
      }),
    });
  });

  await page.route('**/layout/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        site: shellSite,
        header_menu_id: null,
        header_links: shellHeaderLinks,
        menus: [],
        footer: null,
      }),
    });
  });

  // All of the site's CSS ships with the bundle; the backend theme adds only the Site
  // Settings tokens and custom CSS, which these specs do not need (the bundle carries
  // fallback tokens).
  await page.route('**/layout/theme.css*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/css',
      body: ':root {}',
    });
  });

  await page.route('**/analytics/pageview/', async (route) => {
    await route.fulfill({status: 204});
  });

  await page.route('**/assistant/config/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        enabled: false,
        welcome_message: '',
        starter_questions: [],
        unavailable_message: 'Assistant disabled in fixture-backed browser tests.',
        max_message_chars: 2000,
      }),
    });
  });

}
