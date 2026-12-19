import {SafeHtml} from '@/components/SafeHtml/SafeHtml';
import type {WinnersCustomHtmlPosition, WinnersDisplay} from '@/features/events/api';
import {customHtmlAt} from './winnersModel';
import {fillPlaceholders, type PlaceholderValues} from './winnersPlaceholders';

interface WinnersCustomHtmlProps {
  display: WinnersDisplay;
  position: WinnersCustomHtmlPosition;
  /** What the blocks' synced info ({{winner 1}} and the like) stands for in this section (placeholderValues). */
  values: PlaceholderValues;
}

/**
 * The custom HTML blocks at one point of the winners section (the Winners display page's Custom HTML), in list order;
 * nothing when there are none. The backend sanitizes each block, its synced info is filled in HTML-escaped, and
 * SafeHtml sanitizes the result again, as for CMS rich text.
 */
export const WinnersCustomHtml = ({display, position, values}: WinnersCustomHtmlProps) => {
  const blocks = customHtmlAt(display, position);
  if (blocks.length === 0) return null;
  return (
    <div className="schedule-winners-custom" data-custom-html-position={position}>
      {blocks.map((block, index) => (
        <SafeHtml
          key={`${index}-${block.id}`}
          html={fillPlaceholders(block.html, values).html}
          className="schedule-winners-custom-block"
        />
      ))}
    </div>
  );
};
