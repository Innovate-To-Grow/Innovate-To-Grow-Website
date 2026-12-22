import {useEffect, type RefObject} from 'react';

/**
 * Inside an admin preview frame, posts the document height to the parent window so it can size the
 * frame: right away, after a few delays (late images and fonts) and on every resize. Nothing is
 * posted until there is ``content`` and a trusted ``targetOrigin``, or outside a frame. A change to
 * ``content`` or ``extra`` reports again.
 *
 * The document is never shorter than the frame, so its height can only grow the frame. A page whose
 * content also shrinks (the winners preview, switching styles) passes ``measure``: the bottom edge of
 * that element is reported instead.
 */
export function useReportFrameHeight(
  messageType: string,
  nonce: string,
  targetOrigin: string,
  content: unknown,
  extra: unknown = null,
  measure?: RefObject<HTMLElement | null>,
): void {
  useEffect(() => {
    if (!content || !targetOrigin || window.parent === window) return;
    const element = measure?.current ?? null;

    const documentHeight = () =>
      Math.max(
        document.documentElement.scrollHeight,
        document.body ? document.body.scrollHeight : 0,
        document.documentElement.offsetHeight,
        document.body ? document.body.offsetHeight : 0,
      );

    const reportHeight = () => {
      const height = element ? Math.ceil(element.getBoundingClientRect().bottom + window.scrollY) : documentHeight();
      if (height > 0) {
        window.parent.postMessage({type: messageType, nonce, height}, targetOrigin);
      }
    };

    reportHeight();
    const timers = [
      window.setTimeout(reportHeight, 100),
      window.setTimeout(reportHeight, 500),
      window.setTimeout(reportHeight, 1500),
    ];
    const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(reportHeight) : null;
    if (resizeObserver) {
      resizeObserver.observe(document.documentElement);
      if (document.body) resizeObserver.observe(document.body);
      if (element) resizeObserver.observe(element);
    }
    window.addEventListener('load', reportHeight);
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
      resizeObserver?.disconnect();
      window.removeEventListener('load', reportHeight);
    };
  }, [content, extra, measure, messageType, nonce, targetOrigin]);
}
