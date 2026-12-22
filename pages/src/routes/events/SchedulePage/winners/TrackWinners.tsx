import type {CSSProperties} from 'react';
import {scheduleToneClass} from '@/features/events/schedule/scheduleTones';
import type {WinnerSection} from './winnersModel';

/** Each class's winning tracks (`sections` holds only those): a row of cells in the class's presentation-grid colours. */
export const TrackWinners = ({sections}: {sections: WinnerSection[]}) => (
  <div className="schedule-winners" data-embed-section="schedule-winners-tracks">
    {sections.map((section) => (
      <div className="schedule-winners-group" key={section.id}>
        <h3 className="schedule-class-label schedule-winners-group-title">
          {section.label} ({section.code})
        </h3>
        <div
          className="schedule-winners-grid"
          style={{'--winner-column-count': section.tracks.length} as CSSProperties}
        >
          {section.tracks.map((track, index) => (
            <article className={`schedule-winner-card ${scheduleToneClass(section.code, index)}`} key={track.id}>
              <div className="schedule-winner-card-header">
                <p className="schedule-winner-track">Track {track.track_number}</p>
              </div>
              <div className="schedule-winner-card-body">
                <p className="schedule-winner-topic">{track.topic}</p>
                <p className="schedule-winner-name">{track.winner}</p>
              </div>
            </article>
          ))}
        </div>
      </div>
    ))}
  </div>
);
