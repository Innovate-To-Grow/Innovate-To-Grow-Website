import {APP_PAGE_TITLES} from '@/hooks/useAppPage';
import {siteNameFor} from '@/hooks/useLayout';
import type {PublicSite} from '@/types/layout';
import {DEFAULT_PAST_PROJECT_SHARE_NAME, DEFAULT_PROJECT_SHARE_NAME} from '@/features/projects/api/constants';
import {ALL_PROJECTS_CATALOG, PAST_PROJECTS_CATALOG} from '@/features/projects/catalog/catalogs';
import type {ProjectGridRow} from '../../../grid/contracts/projectGrid';

/** How a curation names the list its projects come from: on its shared page and in its exports. */
export interface CurationBranding {
  /** The shared page's eyebrow, over the curation's name. */
  eyebrow: string;
  /** The line under an export's title. Left out, the exporters' own: "Innovate to Grow Past Projects". */
  exportHeading?: string;
  /** What an export's file name starts with ("past-projects-spring-picks.pdf"). */
  filePrefix: string;
  /**
   * The name of a curation saved without one or any note text of its owner's, as the server gives it
   * (shares.names.default_share_name), and what one stored with a blank name is shown as.
   */
  defaultName: string;
  /** Where the shared page sends a visitor who wants to make a list of their own, and the link's words. */
  searchLink: {to: string; label: string};
}

/**
 * A saved list with any current-semester team belongs to All Projects. Use the familiar short labels
 * for the original catalog titles, and the editor's exact capitalization for renamed pages.
 */
export function curationBranding(
  rows: readonly Pick<ProjectGridRow, 'catalog'>[],
  site?: PublicSite,
): CurationBranding {
  const current = rows.some(row => row.catalog === 'current');
  const path = current ? ALL_PROJECTS_CATALOG.path : PAST_PROJECTS_CATALOG.path;
  const title = site?.app_pages?.[path]?.title || APP_PAGE_TITLES[path];
  const renamed = title !== APP_PAGE_TITLES[path];
  const siteName = siteNameFor(site);
  const heading = current && !renamed ? 'Projects' : title;
  const search = current ? 'Search all projects' : 'Search all past projects';
  return {
    eyebrow: `Curation · ${title}`,
    exportHeading: current || site ? `${siteName} ${heading}` : undefined,
    filePrefix: current ? 'projects' : 'past-projects',
    defaultName: current ? DEFAULT_PROJECT_SHARE_NAME : DEFAULT_PAST_PROJECT_SHARE_NAME,
    searchLink: {to: path, label: renamed ? `Search ${title}` : search},
  };
}
