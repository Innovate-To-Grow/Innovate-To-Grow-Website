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
    return payload.data;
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
