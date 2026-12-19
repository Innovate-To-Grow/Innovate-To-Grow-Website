import {SafeHtml} from '@/components/SafeHtml/SafeHtml';
import type {WinnersCustomHtmlPosition, WinnersDisplay} from '@/features/events/api';
import {customHtmlAt} from './winnersModel';

interface WinnersCustomHtmlProps {
  display: WinnersDisplay;
  position: WinnersCustomHtmlPosition;
}

/**
 * The custom HTML blocks at one point of the winners section (the Winners display page's Custom HTML), in list order;
 * nothing when there are none. The backend sanitizes each block and SafeHtml sanitizes it again, as for CMS rich text.
 */
export const WinnersCustomHtml = ({display, position}: WinnersCustomHtmlProps) => {
  const blocks = customHtmlAt(display, position);
  if (blocks.length === 0) return null;
  return (
    <div className="schedule-winners-custom" data-custom-html-position={position}>
      {blocks.map((block, index) => (
        <SafeHtml key={`${index}-${block.id}`} html={block.html} className="schedule-winners-custom-block" />
      ))}
    </div>
  );
};
