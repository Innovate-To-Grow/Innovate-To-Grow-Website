import type {EventSchedulePayload} from '../../src/features/events/api';
import type {NewsArticle, PaginatedResponse} from '../../src/features/news/api';
import type {CMSEmbedResponse, CMSPageResponse, CMSSponsorsResponse} from '../../src/features/cms/api';
import type {
  AssistantChatSuccessBody,
  AssistantChatUnavailableBody,
  AssistantConfig,
} from '../../src/features/assistant/api';

export function newsArticle(overrides: Partial<NewsArticle> = {}): NewsArticle {
  return {
    id: 'news-e2e-1',
    title: 'E2E News Headline',
    source_url: 'https://news.ucmerced.edu/e2e',
    summary: 'A concise summary of the E2E news article.',
    image_url: '',
    author: 'Newsroom',
    published_at: '2026-04-01T12:00:00Z',
    ...overrides,
  };
}

export function newsList(
  options: {count?: number; page?: number; pageSize?: number; results?: NewsArticle[]} = {},
): PaginatedResponse<NewsArticle> {
  const pageSize = options.pageSize ?? 12;
  const page = options.page ?? 1;
  const results =
    options.results ??
    Array.from({length: Math.min(pageSize, options.count ?? 3)}, (_, i) =>
      newsArticle({id: `news-e2e-${(page - 1) * pageSize + i + 1}`, title: `E2E News ${(page - 1) * pageSize + i + 1}`}),
    );
  const count = options.count ?? results.length;
  return {
    count,
    next: page * pageSize < count ? `/news/?page=${page + 1}&page_size=${pageSize}` : null,
    previous: page > 1 ? `/news/?page=${page - 1}&page_size=${pageSize}` : null,
    results,
  };
}

export function schedulePayload(overrides: Partial<EventSchedulePayload> = {}): EventSchedulePayload {
  return {
    event: {
      id: 'event-e2e',
      name: 'E2E Showcase',
      date: '2026-05-01',
      location: 'E2E Hall',
      description: 'End-to-end showcase schedule.',
    },
    show_winners: false,
    grand_winners: [],
    expo: {title: 'Expo', location: 'Lobby', items: []},
    presentations_title: 'Presentations',
    sections: [],
    awards: {title: 'Awards', location: 'Main Stage', items: []},
    projects: [
      {
        id: 'project-e2e-1',
        track: 1,
        order: 3,
        year_semester: '2026 Spring',
        class_code: 'CSE 120',
        team_number: '7',
        team_name: 'Team Helix',
        project_title: 'Adaptive Irrigation Dashboard',
        organization: 'Acme Corp',
        industry: 'Agriculture',
        abstract: 'A dashboard that optimizes irrigation schedules.',
        student_names: 'Ada Lovelace, Alan Turing',
        is_presenting: true,
        tooltip: '',
      },
    ],
    ...overrides,
  };
}

export const E2E_SPONSOR_IDS = {
  acme: '00000000-0000-4000-8000-000000000001',
  globex: '00000000-0000-4000-8000-000000000002',
  initech: '00000000-0000-4000-8000-000000000003',
} as const;

/** `GET /cms/sponsors/`: Acme Corp in 2025; Globex and Initech in 2024. */
export function cmsSponsorWall(overrides: Partial<CMSSponsorsResponse> = {}): CMSSponsorsResponse {
  return {
    years: [
      {year: 2025, sponsors: [{id: E2E_SPONSOR_IDS.acme, name: 'Acme Corp', logo_url: '', website: ''}]},
      {
        year: 2024,
        sponsors: [
          {id: E2E_SPONSOR_IDS.globex, name: 'Globex', logo_url: '', website: 'https://globex.example.com'},
          {id: E2E_SPONSOR_IDS.initech, name: 'Initech', logo_url: '', website: ''},
        ],
      },
    ],
    ...overrides,
  };
}

export function cmsAcknowledgementPage(overrides: Partial<CMSPageResponse> = {}): CMSPageResponse {
  return {
    slug: 'acknowledgement',
    route: '/acknowledgement',
    title: 'Partners & Sponsors',
    page_css_class: '',
    meta_description: '',
    blocks: [
      {
        block_type: 'rich_text',
        sort_order: 0,
        data: {heading: 'Partners & Sponsors', heading_level: 1, body_html: '<p>Thank you to our sponsors.</p>'},
      },
      {
        block_type: 'sponsor_custom_wall',
        sort_order: 10,
        // Sponsors come from `GET /cms/sponsors/` (see `cmsSponsorWall`): mock it for the grid to render.
        data: {heading: '2025 Sponsors', years: [2025]},
      },
    ],
    ...overrides,
  };
}

// -- assistant -----------------------------------------------------------

export function assistantConfig(overrides: Partial<AssistantConfig> = {}): AssistantConfig {
  return {
    enabled: true,
    welcome_message: 'Hi! I can help answer questions about Innovate to Grow.',
    starter_questions: [
      'What is Innovate to Grow?',
      'How do I get involved as a sponsor?',
      'When is the next event?',
    ],
    unavailable_message: 'The assistant is currently unavailable.',
    max_message_chars: 2000,
    ...overrides,
  };
}

export function assistantChatSuccess(
  overrides: Partial<AssistantChatSuccessBody> = {},
): AssistantChatSuccessBody {
  return {
    available: true,
    reply: 'Innovate to Grow is a program at UC Merced that connects students with industry sponsors.',
    usage: {inputTokens: 50, outputTokens: 20, totalTokens: 70},
    ...overrides,
  };
}

export function assistantChatUnavailable(
  overrides: Partial<AssistantChatUnavailableBody> = {},
): AssistantChatUnavailableBody {
  return {
    available: false,
    message: 'The assistant is currently unavailable.',
    ...overrides,
  };
}

// -- CMS embed -----------------------------------------------------------

export function cmsEmbedResponse(overrides: Partial<CMSEmbedResponse> = {}): CMSEmbedResponse {
  return {
    widget_type: 'blocks',
    blocks: [
      {
        block_type: 'rich_text',
        sort_order: 0,
        data: {body_html: '<p>Embedded content block.</p>'},
      },
    ],
    page_css_class: '',
    ...overrides,
  };
}

// -- generic CMS page ----------------------------------------------------

export function cmsPageResponse(overrides: Partial<CMSPageResponse> = {}): CMSPageResponse {
  return {
    slug: 'about',
    route: '/about',
    title: 'About Us',
    page_css_class: '',
    meta_description: '',
    blocks: [
      {
        block_type: 'rich_text',
        sort_order: 0,
        data: {body_html: '<h2>Who We Are</h2><p>Innovate to Grow connects UC Merced students with industry.</p>'},
      },
    ],
    ...overrides,
  };
}
