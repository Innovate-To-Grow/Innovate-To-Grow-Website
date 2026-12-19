import type {WinnersDisplay} from '@/features/events/api';
import {GrandAwards} from './GrandAwards';
import {TrackWinners} from './TrackWinners';
import {winningSections, type WinnerSection, type WinnersData} from './winnersModel';

interface WinnersSectionProps {
  data: WinnersData;
  sections: WinnerSection[];
  /** The schedule's Winners display settings, resolved (resolveWinnersDisplay). */
  display: WinnersDisplay;
}

/**
 * The winners section: the heading, the grand awards, then each class's winning tracks, as the schedule's Winners
 * display settings say; the defaults render today's look. Site Settings custom CSS can rely on today's class names and
 * on data-schedule-id, data-grand-style and data-tracks-layout (docs/cms-admin/theme-and-custom-css.md).
 */
export const WinnersSection = ({data, sections, display}: WinnersSectionProps) => {
  const grandWinners = display.grand.show ? (data.grand_winners ?? []) : [];
  const trackSections = display.tracks.show ? winningSections(sections) : [];

  return (
    <section
      className="schedule-page-section schedule-page-section-winners"
      data-embed-section="schedule-winners"
      data-schedule-id={data.event.id}
      data-grand-style={display.grand.style}
      data-tracks-layout="grid"
    >
      <div className="schedule-winners-hero">
        <h2 className="itg-section-title schedule-page-section-title schedule-winners-title">
          <span className="schedule-winners-title-emphasis">{display.heading}</span>
          {display.show_event_name && (
            <>
              {' '}
              <span className="schedule-winners-title-event">{data.event.name}</span>
            </>
          )}
        </h2>
        {grandWinners.length > 0 && <GrandAwards grandWinners={grandWinners} display={display} />}
      </div>
      {trackSections.length > 0 && <TrackWinners sections={trackSections} />}
    </section>
  );
};
