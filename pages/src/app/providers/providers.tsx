import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from 'react-router/dom';
import { createAppRouter } from '@/app/router';
import { Footer, MainMenu, LayoutProvider } from '@/features/layout';
import { HealthCheckProvider } from '@/app/MaintenanceMode';
import { AuthProvider, VerifiedSendStatus } from '@/features/auth';
import { AssistantWidget, shouldMountWidget } from '@/features/assistant';
import { ErrorBoundary } from '@/app/ErrorBoundary';
import {
  SECTION_TITLES_KEY,
  buildHiddenSectionsCss,
  isTruthyParam,
  normalizeHiddenSections,
  parseHiddenSectionsParam,
} from '@/features/cms/components/rendering/hiddenSections';
import {inComponentsLayer} from '@/lib/css';

function injectIsolatedHiddenSections(searchParams: URLSearchParams) {
  const hiddenSections = normalizeHiddenSections([
    ...parseHiddenSectionsParam(searchParams.get('hide-sections')),
    ...(isTruthyParam(searchParams.get('hide-titles')) ? [SECTION_TITLES_KEY] : []),
  ]);
  const css = buildHiddenSectionsCss(hiddenSections);
  if (!css) return;
  const style = document.createElement('style');
  style.id = 'itg-isolated-hide-sections';
  style.textContent = inComponentsLayer(css);
  document.head.appendChild(style);
}

export function mountApp() {
  const router = createAppRouter();
  const _path = window.location.pathname;
  const _searchParams = new URLSearchParams(window.location.search);
  const _isolatedFlag = _searchParams.has('_isolated');
  // shouldMountWidget encodes the same iframe-isolated rule; negate it for the
  // existing isBlockPreview guard so chrome (menu/footer/chatbot) share one source.
  const isBlockPreview = !shouldMountWidget(_path, window.location.search);

  if (_isolatedFlag) {
    injectIsolatedHiddenSections(_searchParams);
  }

  // Mount main app to #root with health check and auth
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <ErrorBoundary>
        <HealthCheckProvider pollingInterval={10000}>
          <AuthProvider>
            <LayoutProvider>
              <RouterProvider router={router} />
            </LayoutProvider>
            <VerifiedSendStatus />
          </AuthProvider>
        </HealthCheckProvider>
      </ErrorBoundary>
    </StrictMode>,
  );

  // Skip menu and footer for isolated iframe routes (admin preview + public embed widget)
  // Mount MainMenu to #menu-root with AuthProvider and LayoutProvider
  // No BrowserRouter needed — navigation is delegated to the app router.
  const menuRoot = document.getElementById('menu-root');
  if (menuRoot && !isBlockPreview) {
    createRoot(menuRoot).render(
      <StrictMode>
        <ErrorBoundary>
          <AuthProvider>
            <LayoutProvider>
              <MainMenu navigate={(to: string) => void router.navigate(to)} />
            </LayoutProvider>
          </AuthProvider>
        </ErrorBoundary>
      </StrictMode>,
    );
  }

  // Mount footer to #footer-root with LayoutProvider
  const footerRoot = document.getElementById('footer-root');
  if (footerRoot && !isBlockPreview) {
    createRoot(footerRoot).render(
      <StrictMode>
        <ErrorBoundary>
          <LayoutProvider>
            <Footer />
          </LayoutProvider>
        </ErrorBoundary>
      </StrictMode>,
    );
  }

  // Mount the public floating chat assistant to #chatbot-root.
  // The assistant shares the layout request so its heading follows Site Settings.
  const chatbotRoot = document.getElementById('chatbot-root');
  if (chatbotRoot && !isBlockPreview) {
    createRoot(chatbotRoot).render(
      <StrictMode>
        <ErrorBoundary>
          <LayoutProvider>
            <AssistantWidget />
          </LayoutProvider>
        </ErrorBoundary>
      </StrictMode>,
    );
  }
}
