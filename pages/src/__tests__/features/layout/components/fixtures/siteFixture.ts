import type {AppPageContent, PublicSite, HeaderLink} from '@/features/layout/api';

export const testSite: PublicSite = {
  site_name: 'Learning Lab',
  meta_description: 'Learn by doing.',
  organization_name: 'Example Institute',
  organization_url: 'https://example.edu/',
  organization_logo_url: '/media/wordmark.png',
  site_logo_url: '/media/logo.jpg',
  compact_logo_url: '/media/compact.png',
  show_header_date: true,
};

export const testLinks: HeaderLink[] = ['Directory', 'Apply', 'Give'].map(label => ({
  id: label,
  label,
  url: `https://example.edu/${label}`,
  open_in_new_tab: true,
  created_at: '',
  updated_at: '',
}));

export const pageLayout = (route: string, title: string, intro: string, fields: Partial<AppPageContent> = {}) => ({
  state: 'ready' as const, menus: [], footer: null, error: null,
  site: {...testSite, site_name: 'Innovate to Grow', app_pages: {[route]: {title, intro, meta_description: '', ...fields}}},
});
