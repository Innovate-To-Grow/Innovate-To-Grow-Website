import { api } from '@/lib/api';
import {
  type CMSEmbedResponse,
  type EventArchiveResponse,
  type CMSKnownBlock,
  type CMSPageRedirectResponse,
  type CMSPageResponse,
  type CMSSponsorsResponse,
} from './types';
import {getWithOneRetry} from './retry';
import {normalizeCMSRoute} from './routes';

export type CMSKnownBlockType = CMSKnownBlock['block_type'];

export type CMSPageFetchResponse = CMSPageResponse | CMSPageRedirectResponse;

export function isCMSPageRedirectResponse(
  response: CMSPageFetchResponse,
): response is CMSPageRedirectResponse {
  return (
    'redirect_to' in response
    && typeof response.redirect_to === 'string'
    && response.permanent === true
  );
}

export async function fetchCMSPage(
  route: string,
  preview = false,
  signal?: AbortSignal,
): Promise<CMSPageFetchResponse> {
  const normalizedRoute = normalizeCMSRoute(route);
  const path = normalizedRoute
    .split('/')
    .filter(Boolean)
    .map((segment) => encodeURIComponent(segment))
    .join('/');
  const params = new URLSearchParams();
  if (preview) params.set('preview', 'true');
  const qs = params.toString();
  const url = `/cms/pages/${path}${path ? '/' : ''}${qs ? `?${qs}` : ''}`;
  return getWithOneRetry<CMSPageFetchResponse>(url, {signal});
}

let homepageRequest: {
  controller: AbortController;
  promise: Promise<CMSPageFetchResponse>;
  consumers: number;
} | null = null;

export function fetchCMSHomepage(signal?: AbortSignal): Promise<CMSPageFetchResponse> {
  if (!homepageRequest) {
    const controller = new AbortController();
    const request = {
      controller,
      consumers: 0,
      promise: getWithOneRetry<CMSPageFetchResponse>('/cms/homepage/', {signal: controller.signal})
      .finally(() => {
        if (homepageRequest === request) homepageRequest = null;
      }),
    };
    homepageRequest = request;
  }

  const request = homepageRequest;
  request.consumers += 1;
  let released = false;
  const release = () => {
    if (released) return;
    released = true;
    request.consumers -= 1;
    queueMicrotask(() => {
      if (request.consumers === 0 && homepageRequest === request) {
        request.controller.abort();
      }
    });
  };

  if (signal?.aborted) {
    release();
    return Promise.reject(new DOMException('The request was aborted.', 'AbortError'));
  }
  signal?.addEventListener('abort', release, {once: true});
  return request.promise.finally(() => {
    signal?.removeEventListener('abort', release);
    release();
  });
}

export async function fetchCMSPreview(
  token: string,
): Promise<CMSPageResponse> {
  const response = await api.get<CMSPageResponse>(
    `/cms/preview/${encodeURIComponent(token)}/`,
  );
  return response.data;
}

export async function fetchCMSLivePreview(
  pageId: string,
): Promise<CMSPageResponse> {
  const response = await api.get<CMSPageResponse>(
    `/cms/live-preview/${encodeURIComponent(pageId)}/`,
  );
  return response.data;
}

// The embed-host allowlist is read by the shared HTML sanitizer, so it lives in lib/api.
export {fetchCMSEmbedHosts, type CMSEmbedHostsResponse} from '@/lib/api/embedHosts';

export async function fetchCMSEmbed(
  embedSlug: string,
): Promise<CMSEmbedResponse> {
  // One retry for 408/429/5xx/network blips: the widget lives in third-party iframes with no retry control.
  return getWithOneRetry<CMSEmbedResponse>(`/cms/embed/${embedSlug}/`);
}

/** Every sponsor grouped by year, for the `sponsor_wall` and `sponsor_custom_wall` blocks. */
export async function fetchCMSSponsors(signal?: AbortSignal): Promise<CMSSponsorsResponse> {
  const response = await api.get<CMSSponsorsResponse>('/cms/sponsors/', {signal});
  return response.data;
}

// Re-exported so '@/features/cms/api' keeps its public surface.
export type {CMSBlock, CMSEmbedResponse, CMSEmbedWidgetType, CMSKnownBlock, CMSPageRedirectResponse, CMSPageResponse, CMSSponsor, CMSSponsorsResponse, CMSUnknownBlock} from './types';
export {normalizeCMSRoute} from './routes';

export type {EventArchiveResponse} from './types';

export function fetchEventArchive(slug: string, signal?: AbortSignal) {
  return getWithOneRetry<EventArchiveResponse>(`/cms/event-archives/${encodeURIComponent(slug)}/`, {signal});
}
