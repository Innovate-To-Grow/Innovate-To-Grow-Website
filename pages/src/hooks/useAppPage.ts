import type {AppPageContent} from '@/types/layout';
import {useLayout} from './useLayout';

// Keep a usable heading while the layout loads or when the server is offline.
// Introductions and search copy come exclusively from CMS > App Pages.
export const APP_PAGE_TITLES = {
  '/news': 'News',
  '/current-projects': 'Current Projects',
  '/presenting-teams': 'Presenting Teams',
  '/past-projects': 'Past Projects',
  '/all-projects': 'All Projects',
  '/schedule': 'Event Schedule',
  '/event-registration': 'Event Registration',
  '/subscribe': 'Subscriptions',
};

export type AppPageRoute = keyof typeof APP_PAGE_TITLES;

export const useAppPage = (route: AppPageRoute): AppPageContent =>
  useLayout().site?.app_pages?.[route] ?? {title: APP_PAGE_TITLES[route], intro: '', meta_description: ''};
