import type {FooterContentData, FooterContentResponse} from '@/features/layout/api';

export const makeFooter = (content: FooterContentData = {}): FooterContentResponse => ({
  id: 'footer-id',
  name: 'Footer',
  slug: 'footer',
  content,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
});
