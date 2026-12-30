import {describe, expect, it} from 'vitest';

import type {MenuItem} from '@/features/layout/api';
import {ariaCurrentFor, menuItemPath, normalizePath, resolveSection} from '@/features/layout/components/MainMenu/parts/sections';

const item = (title: string, url: string, children: MenuItem[] = [], type: MenuItem['type'] = 'app'): MenuItem => ({
  title,
  url,
  type,
  open_in_new_tab: false,
  children,
});

// Mirrors the production main menu (GET /api/layout/), including its duplicates:
// /project-submission is both a top-level item and a Projects child, /students is
// a top-level section and an Events child, /event is the Events url and its first child.
const MENU: MenuItem[] = [
  item('Home', '/', [], 'home'),
  item('About', '/about', [item('Engineering Capstone', '/engineering-capstone'), item('Software Eng. Capstone', '/software-capstone')]),
  item('Events', '/event', [
    item('Event Info', '/event'),
    item('Registration', '/event-registration'),
    item('Schedule', '/schedule'),
    item('For Judges', '/judges'),
    item('For Students', '/students'),
    item('Past Events', '/past-events'),
  ]),
  item('Projects', '/projects', [
    item('Current Projects', '/current-projects'),
    item('Past Projects', '/past-projects'),
    item('Project Submission', '/project-submission'),
    item('Sample Proposals', '/sample-proposals'),
  ]),
  item('Partner with Us', '/partnership', [item('Newsletter', '/subscribe'), item('Judge', '/judges')]),
  item('Students', '/students', [item('Student Agreement', '/student-agreement')]),
  item('Project Submission', '/project-submission'),
  item('News', '/news'),
];

const titleOf = (index: number | null) => (index === null ? null : MENU[index].title);

describe('normalizePath', () => {
  it('drops query, hash, duplicate and trailing slashes, and case', () => {
    expect(normalizePath('/Past-Projects/?x=1#top')).toBe('/past-projects');
    expect(normalizePath('//news//')).toBe('/news');
    expect(normalizePath('')).toBe('/');
    expect(normalizePath('/')).toBe('/');
  });
});

describe('menuItemPath', () => {
  it('returns same-origin paths only', () => {
    expect(menuItemPath({url: '/event-registration?event=spring'})).toBe('/event-registration');
    expect(menuItemPath({url: `${window.location.origin}/news/`})).toBe('/news');
    expect(menuItemPath({url: 'https://www.ucmerced.edu/about'})).toBeNull();
    expect(menuItemPath({url: '//evil.example/x'})).toBeNull();
    expect(menuItemPath({url: '#anchor'})).toBeNull();
    expect(menuItemPath({url: ''})).toBeNull();
  });
});

describe('resolveSection', () => {
  it('maps a child page to its section', () => {
    const match = resolveSection(MENU, '/current-projects');
    expect(titleOf(match.menuIndex)).toBe('Projects');
    expect(match).toMatchObject({currentPath: '/current-projects', isExact: true});
  });

  it('underlines a top-level item whose own url is the page', () => {
    expect(titleOf(resolveSection(MENU, '/project-submission').menuIndex)).toBe('Project Submission');
    expect(titleOf(resolveSection(MENU, '/students').menuIndex)).toBe('Students');
    expect(titleOf(resolveSection(MENU, '/event').menuIndex)).toBe('Events');
  });

  it('uses the first section in menu order when a page is listed twice', () => {
    expect(titleOf(resolveSection(MENU, '/judges').menuIndex)).toBe('Events');
  });

  it('maps detail routes onto their list page (not exact)', () => {
    expect(resolveSection(MENU, '/projects/3f2a')).toMatchObject({currentPath: '/current-projects', isExact: false});
    expect(resolveSection(MENU, '/past-projects/project/9')).toMatchObject({currentPath: '/past-projects', isExact: false});
    expect(resolveSection(MENU, '/past-projects/share-123')).toMatchObject({currentPath: '/past-projects', isExact: false});
    expect(titleOf(resolveSection(MENU, '/news/42').menuIndex)).toBe('News');

    const event = resolveSection(MENU, '/events/spring-2026');
    expect(titleOf(event.menuIndex)).toBe('Events');
    expect(event.currentPath).toBe('/past-events');
  });

  it('maps both kinds of project page onto All Projects when the menu lists only that', () => {
    const menu = [item('Home', '/', [], 'home'), item('Explore', '/explore', [item('All Projects', '/all-projects')])];

    expect(resolveSection(menu, '/projects/3f2a')).toMatchObject({menuIndex: 1, currentPath: '/all-projects', isExact: false});
    expect(resolveSection(menu, '/past-projects/project/9')).toMatchObject({
      menuIndex: 1,
      currentPath: '/all-projects',
      isExact: false,
    });
    expect(resolveSection(menu, '/all-projects')).toMatchObject({menuIndex: 1, currentPath: '/all-projects', isExact: true});
    // A menu that lists the project's own list still marks that one.
    expect(resolveSection(MENU, '/projects/3f2a').currentPath).toBe('/current-projects');
    expect(resolveSection(MENU, '/past-projects/project/9').currentPath).toBe('/past-projects');
  });

  it("maps a curation's shared page onto All Projects when the menu lists only that", () => {
    const menu = [item('Home', '/', [], 'home'), item('Explore', '/explore', [item('All Projects', '/all-projects')])];

    // All Projects saves its curations at /past-projects/:shareId too.
    expect(resolveSection(menu, '/past-projects/share-123')).toMatchObject({
      menuIndex: 1,
      currentPath: '/all-projects',
      isExact: false,
    });
    // A menu that lists Past Projects still marks that one, even when it lists All Projects first.
    expect(resolveSection(MENU, '/past-projects/share-123').currentPath).toBe('/past-projects');
    const both = [item('All Projects', '/all-projects'), item('Past Projects', '/past-projects')];
    expect(resolveSection(both, '/past-projects/share-123')).toMatchObject({menuIndex: 1, currentPath: '/past-projects'});
  });

  it('falls back to the closest ancestor page for nested CMS pages', () => {
    const match = resolveSection(MENU, '/about/history');
    expect(titleOf(match.menuIndex)).toBe('About');
    expect(match).toMatchObject({currentPath: '/about', isExact: false});
  });

  it('underlines Home on the home page and nothing on pages outside the menu', () => {
    expect(titleOf(resolveSection(MENU, '/').menuIndex)).toBe('Home');
    expect(resolveSection(MENU, '/login')).toMatchObject({menuIndex: null});
    expect(resolveSection([], '/current-projects')).toMatchObject({menuIndex: null});
    expect(resolveSection(null, '/news')).toMatchObject({menuIndex: null});
  });
});

describe('ariaCurrentFor', () => {
  it('distinguishes the page itself from a mapped list page', () => {
    expect(ariaCurrentFor('/news', {currentPath: '/news', isExact: true})).toBe('page');
    expect(ariaCurrentFor('/news', {currentPath: '/news', isExact: false})).toBe('true');
    expect(ariaCurrentFor('/about', {currentPath: '/news', isExact: true})).toBeUndefined();
    expect(ariaCurrentFor(null, {currentPath: '/news', isExact: true})).toBeUndefined();
  });
});

it('follows the chosen archive index after a CMS route change and still prefers an exact menu entry', () => {
  const menu = [item('Past Events', '/past-events'), item('History', '/our-history')];
  const detail = '/events/2029-spring';
  expect(resolveSection(menu, detail, '/our-history')).toEqual({
    currentPath: '/our-history', menuIndex: 1, isExact: false,
  });
  expect(resolveSection([...menu, item('Spring', detail)], detail, '/our-history').isExact).toBe(true);
});
