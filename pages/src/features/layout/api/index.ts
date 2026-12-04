import { api } from '@/lib/api';

// ======================== Footer ========================

export interface FooterLink {
  label: string;
  href: string;
  target?: string | null;
  rel?: string | null;
}

export interface FooterCTAButton {
  label: string;
  href: string;
  style?: 'blue' | 'gold';
}

export interface FooterColumn {
  title?: string;
  body_html?: string | null;
  links?: FooterLink[];
}

export interface FooterSocialLink {
  href: string;
  icon_class: string;
  aria_label?: string | null;
  target?: string | null;
  rel?: string | null;
}

export interface FooterContentData {
  cta_buttons?: FooterCTAButton[];
  contact_html?: string | null;
  columns?: FooterColumn[];
  social_links?: FooterSocialLink[];
  copyright?: string | null;
  footer_links?: FooterLink[];
}

export interface FooterContentResponse {
  id: string;
  name: string;
  slug: string;
  content: FooterContentData;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

// ======================== Header links ========================

/** A university link in the header's blue bar and the phone menu (Admin → Content Management → Header Links). */
export interface HeaderLink {
  id: string;
  label: string;
  url: string;
  open_in_new_tab: boolean;
  created_at: string;
  updated_at: string;
}

// ======================== Menu Types ========================

export interface MenuItem {
  type: 'external' | 'app' | 'home';
  title: string;
  url: string;
  icon?: string | null;
  open_in_new_tab: boolean;
  children: MenuItem[];
}

export interface Menu {
  id: string;
  name: string;
  display_name: string;
  description: string | null;
  items: MenuItem[];
  created_at: string;
  updated_at: string;
}

export interface LayoutData {
  menus: Menu[];
  /** Absent from a backend older than the Header Links admin; the header then shows its built-in defaults. */
  header_links?: HeaderLink[];
  footer: FooterContentResponse | null;
}

/** Bump when cached JSON shape is incompatible. */
export const LAYOUT_CACHE_VERSION = 3;

const LAYOUT_CACHE_STORAGE_KEY = 'itg-layout-v3';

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
      data: {menus: data.menus, header_links: data.header_links, footer: data.footer},
    };
    storage.setItem(LAYOUT_CACHE_STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // QuotaExceededError or private mode — ignore
  }
}

/** In-flight dedupe: multiple LayoutProvider roots share one network request. */
let layoutFetchInFlight: Promise<LayoutData> | null = null;

export const fetchLayoutData = async (): Promise<LayoutData> => {
  if (!layoutFetchInFlight) {
    layoutFetchInFlight = api
      .get<LayoutData>('/layout/')
      .then((response) => ({
        menus: response.data.menus,
        header_links: response.data.header_links,
        footer: response.data.footer,
      }))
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
