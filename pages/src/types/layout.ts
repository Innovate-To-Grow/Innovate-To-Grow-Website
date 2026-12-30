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
  hide_title?: boolean;
  show_social_links?: boolean;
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

export interface AppPageContent {
  title: string;
  intro: string;
  meta_description: string;
  // Each page only exposes fields used by its own secondary sections.
  section_heading?: string;
  section_intro?: string;
  section_note?: string;
  search_placeholder?: string;
  empty_heading?: string;
  empty_message?: string;
}

export interface PublicSite {
  app_pages?: Record<string, AppPageContent>;
  event_archive_index?: {route: string; title: string} | null;
  site_name: string;
  site_short_name?: string;
  meta_description: string;
  organization_name: string;
  organization_url: string;
  privacy_route?: string;
  organization_privacy_url?: string;
  organization_logo_url: string;
  site_logo_url: string;
  compact_logo_url: string;
  site_icon_url?: string;
  show_header_date: boolean;
}

export interface LayoutData {
  site?: PublicSite;
  header_menu_id?: string | null;
  menus: Menu[];
  /** A missing or empty list never restores deactivated links. */
  header_links?: HeaderLink[];
  footer: FooterContentResponse | null;
}
