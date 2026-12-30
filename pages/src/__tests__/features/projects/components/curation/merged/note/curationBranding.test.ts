import {describe, expect, it} from 'vitest';

import {testSite} from '@/__tests__/features/layout/components/fixtures/siteFixture';
import {curationBranding} from '@/features/projects/components/curation/merged/note/curationBranding';

describe('curationBranding', () => {
  it('uses the current CMS names on shared pages and export headings', () => {
    const site = {...testSite, app_pages: {
      '/past-projects': {title: 'Student archive', intro: '', meta_description: ''},
      '/all-projects': {title: 'Project catalog', intro: '', meta_description: ''},
    }};
    expect(curationBranding([], site)).toMatchObject({
      eyebrow: 'Curation · Student archive',
      exportHeading: 'Learning Lab Student archive',
      searchLink: {to: '/past-projects', label: 'Search Student archive'},
    });
    expect(curationBranding([{catalog: 'current'}], site)).toMatchObject({
      eyebrow: 'Curation · Project catalog',
      exportHeading: 'Learning Lab Project catalog',
      searchLink: {to: '/all-projects', label: 'Search Project catalog'},
    });
  });

  it('names a curation holding a current-semester project as All Projects', () => {
    expect(curationBranding([{catalog: 'archive'}, {catalog: 'current'}])).toEqual({
      eyebrow: 'Curation · All Projects',
      exportHeading: 'Innovate to Grow Projects',
      filePrefix: 'projects',
      // As the server names it when saved without a name (shares.names.DEFAULT_PROJECT_SHARE_NAME).
      defaultName: 'Project Curation',
      searchLink: {to: '/all-projects', label: 'Search all projects'},
    });
  });

  it('keeps the Past Projects names for archive projects only, and for rows from before the catalog field', () => {
    for (const rows of [[{catalog: 'archive' as const}, {}], [{}], []]) {
      expect(curationBranding(rows)).toEqual({
        eyebrow: 'Curation · Past Projects',
        filePrefix: 'past-projects',
        defaultName: 'Past Project Curation',
        searchLink: {to: '/past-projects', label: 'Search all past projects'},
      });
    }
  });
});
