import '@/features/events/schedule/scheduleShared.css';
import '../styles/SchedulePage.css';
import '../styles/scheduleWinnersPreview.css';
import {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {resolveWinnersDisplay} from '@/features/events/api';
import {usePageTitle} from '@/hooks/usePageTitle';
import {useReportFrameHeight} from '@/hooks/useReportFrameHeight';
import {
  getExpectedPreviewNonce,
  getInitialReadyTargetOrigins,
  getTrustedReferrerOrigin,
  isTrustedParentOrigin,
  normalizeOrigin,
} from '@/lib/preview';
import {orderSections} from '../schedule/scheduleModel';
import {parseWinnersPreviewMessage, type WinnersPreviewMessage} from './previewMessage';
import {WinnersSection} from './WinnersSection';
import {hiddenSectionReasons} from './winnersModel';
import {placeholderValues, unmatchedPlaceholders} from './winnersPlaceholders';

/** Synced info in the custom HTML that matches nothing: the site just leaves it out, so only the preview says so. */
const UnmatchedPlaceholders = ({words}: {words: string[]}) => (
  <div className="schedule-winners-preview-banner" data-preview-warning="unmatched-placeholders">
    <p className="schedule-winners-preview-banner-title">
      Some synced info in your custom HTML matches nothing, so visitors see nothing in its place:
    </p>
    <p>{words.join(', ')}</p>
    <p>Check the spelling and the number, or add it with the Insert synced info buttons above the HTML box.</p>
  </div>
);

/**
 * The admin's Winners display preview: the real winners section, styled by the bundle and the saved theme, rendering
 * the schedule's winners with the unsaved settings the admin page posts, above a warning for synced info that matches
 * nothing. Same trust rules as /_footer-preview (lib/preview). It fetches nothing itself.
 *
 *   iframe URL: /_winners-preview?nonce=<per-iframe random value>
 *   parent → iframe: { type: 'schedule-winners-preview', nonce, seq, payload, context }
 *   iframe → parent: { type: 'schedule-winners-preview-ready' | '…-rendered' | '…-resize', nonce, seq?, height? }
 *
 * A message older than the one shown (a lower seq) is dropped; "rendered" names the seq on screen, so the admin page
 * calls its preview current only once the latest settings are drawn.
 */
export const WinnersPreviewPage = () => {
  const [expectedNonce] = useState(getExpectedPreviewNonce);
  const [trustedParentOrigin, setTrustedParentOrigin] = useState(getTrustedReferrerOrigin);
  const [message, setMessage] = useState<WinnersPreviewMessage | null>(null);
  const latestSeq = useRef(Number.NEGATIVE_INFINITY);
  const rootRef = useRef<HTMLElement>(null);
  usePageTitle('Winners preview', {noindex: true});

  const handleMessage = useCallback(
    (event: MessageEvent) => {
      if (!expectedNonce || event.source !== window.parent) return;
      const origin = normalizeOrigin(event.origin);
      if (!origin || !isTrustedParentOrigin(origin)) return;
      const parsed = parseWinnersPreviewMessage(event.data, expectedNonce);
      if (!parsed || parsed.seq <= latestSeq.current) return;
      latestSeq.current = parsed.seq;
      setTrustedParentOrigin(origin);
      setMessage(parsed);
    },
    [expectedNonce],
  );

  useEffect(() => {
    window.addEventListener('message', handleMessage);
    if (expectedNonce && window.parent !== window) {
      for (const origin of getInitialReadyTargetOrigins()) {
        window.parent.postMessage({type: 'schedule-winners-preview-ready', nonce: expectedNonce}, origin);
      }
    }
    return () => window.removeEventListener('message', handleMessage);
  }, [expectedNonce, handleMessage]);

  // Runs after React has put this seq on the page.
  useEffect(() => {
    if (!message || !trustedParentOrigin || window.parent === window) return;
    const rendered = {type: 'schedule-winners-preview-rendered', nonce: expectedNonce, seq: message.seq};
    window.parent.postMessage(rendered, trustedParentOrigin);
  }, [expectedNonce, message, trustedParentOrigin]);

  useReportFrameHeight('schedule-winners-preview-resize', expectedNonce, trustedParentOrigin, message, null, rootRef);

  const view = useMemo(() => {
    if (!message) return null;
    const {payload} = message;
    const display = resolveWinnersDisplay(payload.winners_display);
    const sections = orderSections(payload.sections);
    const unmatched = unmatchedPlaceholders(display, placeholderValues(payload, sections, display));
    return {payload, display, sections, unmatched, reasons: hiddenSectionReasons(payload, sections, display)};
  }, [message]);

  return (
    <main className="schedule-page schedule-winners-preview" ref={rootRef}>
      {view ? (
        <>
          {view.reasons.length > 0 && (
            <div className="schedule-winners-preview-banner">
              <p className="schedule-winners-preview-banner-title">Preview only: visitors don't see this section.</p>
              {view.reasons.map((reason) => (
                <p key={reason}>{reason}</p>
              ))}
            </div>
          )}
          {view.unmatched.length > 0 && <UnmatchedPlaceholders words={view.unmatched} />}
          <WinnersSection data={view.payload} sections={view.sections} display={view.display} />
        </>
      ) : (
        <p className="schedule-winners-preview-waiting" role="status">
          Waiting for the winners…
        </p>
      )}
    </main>
  );
};
