import type {WinnersDisplay} from '@/features/events/api';
import {GrandAwards} from './GrandAwards';
import {TrackWinners} from './TrackWinners';
import {WinnersCustomHtml} from './WinnersCustomHtml';
import {
  textSizeHook,
  textSizeScales,
  winningSections,
  type WinnerSection,
  type WinnersData,
} from './winnersModel';
import {placeholderValues} from './winnersPlaceholders';

interface WinnersSectionProps {
  data: WinnersData;
  sections: WinnerSection[];
  /** The schedule's Winners display settings, resolved (resolveWinnersDisplay). */
  display: WinnersDisplay;
}

/**
 * The winners section: the heading, the grand awards, then each class's winning tracks, as the schedule's Winners
 * display settings say; the defaults render today's look. The admin's custom HTML blocks render at their six points
 * (WINNERS_CUSTOM_HTML_POSITIONS), each always in the same place, so a point next to a hidden part simply follows the
 * parts that are shown; their synced info ({{winner 1}}, …) is filled from this section's data (winnersPlaceholders),
 * the same here for visitors and in the admin's preview. A part whose text size is not "default" gets
 * data-<part>-size and its factor on the section (textSizeScales), which scheduleWinnersSizes.css applies on top of the
 * grand-award style. Site Settings custom CSS can rely on today's class names and on data-schedule-id,
 * data-grand-style, data-tracks-layout, the data-*-size hooks and data-custom-html-position
 * (docs/cms-admin/theme-and-custom-css.md).
 */
export const WinnersSection = ({data, sections, display}: WinnersSectionProps) => {
  const grandWinners = display.grand.show ? (data.grand_winners ?? []) : [];
  const trackSections = display.tracks.show ? winningSections(sections) : [];
  const values = placeholderValues(data, sections, display);
  const {sizes} = display;

  return (
    <section
      className="schedule-page-section schedule-page-section-winners"
      data-embed-section="schedule-winners"
      data-schedule-id={data.event.id}
      data-grand-style={display.grand.style}
      data-tracks-layout="grid"
      data-heading-size={textSizeHook(sizes.heading)}
      data-grand-label-size={textSizeHook(sizes.grand_label)}
      data-grand-winner-size={textSizeHook(sizes.grand_winner)}
      data-track-size={textSizeHook(sizes.track)}
      style={textSizeScales(sizes)}
    >
      <WinnersCustomHtml display={display} values={values} position="before_heading" />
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
        <WinnersCustomHtml display={display} values={values} position="after_heading" />
        {grandWinners.length > 0 && <GrandAwards grandWinners={grandWinners} display={display} />}
        <WinnersCustomHtml display={display} values={values} position="after_grand_awards" />
      </div>
      <WinnersCustomHtml display={display} values={values} position="between_grand_and_tracks" />
      {trackSections.length > 0 && <TrackWinners sections={trackSections} />}
      <WinnersCustomHtml display={display} values={values} position="after_track_winners" />
      <WinnersCustomHtml display={display} values={values} position="end_of_section" />
    </section>
  );
};
