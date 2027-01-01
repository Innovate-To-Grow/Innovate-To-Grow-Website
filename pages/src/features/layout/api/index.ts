import { api } from '@/lib/api';

import type {LayoutData} from '@/types/layout';

export type * from '@/types/layout';

/** Bump when cached JSON shape is incompatible. */
export const LAYOUT_CACHE_VERSION = 4;

const LAYOUT_CACHE_STORAGE_KEY = `itg-layout-v${LAYOUT_CACHE_VERSION}`;

interface StoredLayoutPayload {
  v: number;
  data: LayoutData;
}

function isLayoutDataShape(value: unknown): value is LayoutData {
  if (!value || typeof value !== 'object') return false;
  const o = value as Record<string, unknown>;
  return Array.isArray(o.menus) && ('footer' in o);
}

/** sessionStorage, or null when absent; reading the property itself throws when site data is blocked. */
function getSessionStorage(): Storage | null {
  return typeof window === 'undefined' ? null : (window.sessionStorage ?? null);
}

export function readLayoutCache(): LayoutData | null {
  try {
    const storage = getSessionStorage();
    if (!storage) return null;
    const raw = storage.getItem(LAYOUT_CACHE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== 'object') return null;
    const payload = parsed as StoredLayoutPayload;
    if (payload.v !== LAYOUT_CACHE_VERSION || !isLayoutDataShape(payload.data)) {
      return null;
    }
    return publicLayout(payload.data);
  } catch {
    return null;
  }
}

export function writeLayoutCache(data: LayoutData): void {
  try {
    const storage = getSessionStorage();
    if (!storage) return;
    const payload: StoredLayoutPayload = {
      v: LAYOUT_CACHE_VERSION,
      data: publicLayout(data),
    };
    storage.setItem(LAYOUT_CACHE_STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // QuotaExceededError or private mode — ignore
  }
}

function publicLayout({menus, header_links, footer, site, header_menu_id}: LayoutData): LayoutData {
  // Older layouts always put the address and social links in the final column.
  // Current editors can intentionally leave every column option off.
  const columns = footer?.content?.columns;
  if (!site && header_menu_id === undefined && footer && columns?.length &&
      !columns.some(column => column.hide_title !== undefined || column.show_social_links !== undefined)) {
    const last = {...columns[columns.length - 1], hide_title: true, show_social_links: true};
    footer = {...footer, content: {...footer.content, columns: [...columns.slice(0, -1), last]}};
  }
  return {menus, header_links, footer, site, header_menu_id};
}

/** In-flight dedupe: multiple LayoutProvider roots share one network request. */
let layoutFetchInFlight: Promise<LayoutData> | null = null;

export const fetchLayoutData = async (): Promise<LayoutData> => {
  if (!layoutFetchInFlight) {
    layoutFetchInFlight = api
      .get<LayoutData>('/layout/')
      .then((response) => publicLayout(response.data))
      .finally(() => {
        layoutFetchInFlight = null;
      });
  }
  return layoutFetchInFlight;
};

export const clearLayoutCache = (): void => {
  try {
    getSessionStorage()?.removeItem(LAYOUT_CACHE_STORAGE_KEY);
  } catch {
    // ignore
  }
};
