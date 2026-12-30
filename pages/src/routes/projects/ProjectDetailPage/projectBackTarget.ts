import type {ProjectPageLinkState} from '@/features/projects/components/grid/contracts/projectGrid';
import {APP_PAGE_TITLES, type AppPageRoute} from '@/hooks/useAppPage';
import type {PublicSite} from '@/types/layout';

/** Only known project lists can supply a back destination, even if other pages have CMS titles. */
const LIST_ROUTES: readonly AppPageRoute[] = [
  '/current-projects', '/presenting-teams', '/past-projects', '/all-projects', '/schedule',
];

export interface ProjectBackTarget {
  href: string;
  /** "Back to Presenting Teams". */
  label: string;
  /** The list opened this page in this tab, so going back in history returns to it as the visitor left it. */
  openedFromList: boolean;
}

/**
 * Where a project page's back link goes: the list that opened it (with its search and filters), else Past
 * Projects for an archive project and Current Projects for the rest.
 */
export const resolveProjectBackTarget = (
  linkState: unknown,
  isArchiveProject: boolean,
  pages?: PublicSite['app_pages'],
): ProjectBackTarget => {
  const from = (linkState as Partial<ProjectPageLinkState> | null)?.from;
  const path = typeof from === 'string' ? from.split(/[?#]/)[0] : undefined;
  const list = LIST_ROUTES.find(route => route === path);
  const route = list ?? (isArchiveProject ? '/past-projects' : '/current-projects');
  const title = pages?.[route]?.title || APP_PAGE_TITLES[route];
  return {href: list && from ? from : route, label: `Back to ${title}`, openedFromList: Boolean(list)};
};
