import {testSite} from '../components/fixtures/siteFixture';
import {makeFooter} from '../components/Footer/footerFixtures';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  api: {get: mocks.get},
}));

import {
  LAYOUT_CACHE_VERSION,
  clearLayoutCache,
  fetchLayoutData,
  readLayoutCache,
  writeLayoutCache,
} from '@/features/layout/api';

const KEY = 'itg-layout-v4';

function makeData(overrides: Record<string, unknown> = {}) {
  return {menus: [], footer: null, ...overrides};
}

describe('layout api', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  describe('readLayoutCache', () => {
    it('returns null when there is no cached value', () => {
      expect(readLayoutCache()).toBeNull();
    });

    it('returns null when sessionStorage is unavailable', () => {
      vi.stubGlobal('sessionStorage', undefined);
      expect(readLayoutCache()).toBeNull();
    });

    it('returns null for a version mismatch', () => {
      sessionStorage.setItem(KEY, JSON.stringify({v: LAYOUT_CACHE_VERSION + 1, data: makeData()}));
      expect(readLayoutCache()).toBeNull();
    });

    it('returns null for malformed JSON', () => {
      sessionStorage.setItem(KEY, 'not-json{');
      expect(readLayoutCache()).toBeNull();
    });

    it('returns null for a non-object payload', () => {
      sessionStorage.setItem(KEY, '"a string"');
      expect(readLayoutCache()).toBeNull();
    });

    it('returns null for an invalid data shape', () => {
      sessionStorage.setItem(KEY, JSON.stringify({v: LAYOUT_CACHE_VERSION, data: {nope: true}}));
      expect(readLayoutCache()).toBeNull();
    });

    it('returns the cached data when valid', () => {
      const data = makeData({menus: [{id: 'm1'}]});
      sessionStorage.setItem(KEY, JSON.stringify({v: LAYOUT_CACHE_VERSION, data}));
      expect(readLayoutCache()).toEqual(data);
    });
  });

  describe('writeLayoutCache', () => {
    it('caches the selected menu, site identity, archive index and app content', async () => {
      const site = {
        ...testSite, event_archive_index: {title: 'All years', route: '/years'},
        app_pages: {'/news': {title: 'Updates', intro: 'Hello', meta_description: ''}},
      };
      const data = {...makeData(), site, header_menu_id: 'new-menu'};
      mocks.get.mockResolvedValueOnce({data});
      writeLayoutCache(await fetchLayoutData());
      expect(readLayoutCache()).toEqual(data);
    });

    it('stores a versioned payload', () => {
      const data = makeData({menus: [{id: 'm1'}]});
      writeLayoutCache(data);

      const raw = sessionStorage.getItem(KEY)!;
      expect(JSON.parse(raw)).toEqual({v: LAYOUT_CACHE_VERSION, data: {menus: data.menus, footer: null}});
    });

    it('ignores storage write failures', () => {
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new Error('quota');
      });

      expect(() => writeLayoutCache(makeData())).not.toThrow();
    });

    it('no-ops when sessionStorage is unavailable', () => {
      vi.stubGlobal('sessionStorage', undefined);
      expect(() => writeLayoutCache(makeData())).not.toThrow();
    });
  });

  describe('clearLayoutCache', () => {
    it('removes the cached value', () => {
      sessionStorage.setItem(KEY, 'x');
      clearLayoutCache();
      expect(sessionStorage.getItem(KEY)).toBeNull();
    });

    it('ignores remove failures', () => {
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
        throw new Error('boom');
      });

      expect(() => clearLayoutCache()).not.toThrow();
    });

    it('no-ops when sessionStorage is unavailable', () => {
      vi.stubGlobal('sessionStorage', undefined);
      expect(() => clearLayoutCache()).not.toThrow();
    });
  });

  describe('fetchLayoutData', () => {
    it('restores the address column for both network and cached pre-migration layouts', async () => {
      const columns = [{title: 'Resources'}, {title: 'Contact'}];
      const data = {menus: [], footer: makeFooter({columns})};
      const expected = [columns[0], {...columns[1], hide_title: true, show_social_links: true}];
      mocks.get.mockResolvedValueOnce({data});
      expect((await fetchLayoutData()).footer?.content.columns).toEqual(expected);
      sessionStorage.setItem(KEY, JSON.stringify({v: LAYOUT_CACHE_VERSION, data}));
      expect(readLayoutCache()?.footer?.content.columns).toEqual(expected);
      expect(columns[1]).toEqual({title: 'Contact'});
    });

    it('never infers placement for a current layout or overrides explicit column options', async () => {
      const footer = makeFooter({columns: [{title: 'Links'}]});
      const edited = makeFooter({columns: [{title: 'Connect', show_social_links: true}, {hide_title: false}]});
      for (const data of [
        {menus: [], footer, header_menu_id: null},
        {menus: [], footer, site: testSite},
        {menus: [], footer: edited},
      ]) {
        mocks.get.mockResolvedValueOnce({data});
        expect((await fetchLayoutData()).footer).toEqual(data.footer);
      }
    });

    it('fetches and normalizes the layout', async () => {
      const data = {menus: [{id: 'm1'}], footer: {id: 'f1'}};
      mocks.get.mockResolvedValue({data: {...data, extra: true}});

      await expect(fetchLayoutData()).resolves.toEqual({menus: data.menus, footer: data.footer});
      expect(mocks.get).toHaveBeenCalledWith('/layout/');
    });

    it('keeps the header links and caches them with the rest of the layout', async () => {
      const header_links = [{id: 'h1', label: 'Directory', url: 'https://directory.example.edu/', open_in_new_tab: true}];
      mocks.get.mockResolvedValue({data: {menus: [], header_links, footer: null}});

      const data = await fetchLayoutData();
      expect(data.header_links).toEqual(header_links);

      writeLayoutCache(data);
      expect(readLayoutCache()?.header_links).toEqual(header_links);
    });

    it('deduplicates concurrent requests', async () => {
      let resolve!: (value: {data: {menus: unknown[]; footer: unknown}}) => void;
      mocks.get.mockReturnValue(new Promise((next) => {
        resolve = next;
      }));

      const first = fetchLayoutData();
      const second = fetchLayoutData();

      expect(mocks.get).toHaveBeenCalledTimes(1);

      resolve({data: {menus: [], footer: null}});
      await expect(Promise.all([first, second])).resolves.toEqual([
        {menus: [], footer: null},
        {menus: [], footer: null},
      ]);
    });

    it('clears in-flight state after settling', async () => {
      mocks.get.mockResolvedValue({data: {menus: [], footer: null}});

      await fetchLayoutData();
      await fetchLayoutData();

      expect(mocks.get).toHaveBeenCalledTimes(2);
    });
  });
});
