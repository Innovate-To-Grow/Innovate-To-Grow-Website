import type {CSSProperties} from 'react';
import {cleanup, render} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {scheduleToneClass} from '@/features/events/schedule/scheduleTones';
import {WinnersSection} from '@/routes/events/SchedulePage/winners/WinnersSection';
import type {GrandWinner, WinnerSection, WinnersData} from '@/routes/events/SchedulePage/winners/winnersModel';
import {display, winnerSections, winnersData} from './winnersFixtures';

/**
 * Shipping the winners settings must change nothing visitors see: with the default settings the section renders the
 * same DOM as before them, apart from the new data-* hooks. Phase0WinnersSection is a frozen copy of the section as
 * the award-label fix (#1015) left it, in schedule/WinnersSection.tsx.
 */
const PHASE_0_LABELS: Record<string, string> = {
  CAP: 'Engineering Award',
  CSE: 'Software Award',
  CEE: 'Civil & Environmental Award',
  ENGSL: 'Engineering Award',
};
const phase0Label = (gw: GrandWinner) => gw.award?.trim() || (PHASE_0_LABELS[gw.section] ?? 'Grand Award');

const Phase0WinnersSection = ({data, sections}: {data: WinnersData; sections: WinnerSection[]}) => {
  const winnerSections = sections
    .map((section) => ({...section, winnerTracks: section.tracks.filter((track) => track.winner)}))
    .filter((section) => section.winnerTracks.length > 0);
  const grandWinners = data.grand_winners ?? [];

  return (
    <section className="schedule-page-section schedule-page-section-winners" data-embed-section="schedule-winners">
      <div className="schedule-winners-hero">
        <h2 className="itg-section-title schedule-page-section-title schedule-winners-title">
          <span className="schedule-winners-title-emphasis">Winners!</span>{' '}
          <span className="schedule-winners-title-event">{data.event.name}</span>
        </h2>
        {grandWinners.length > 0 && (
          <div className="schedule-grand-winners">
            {grandWinners.map((grandWinner) => (
              <p
                className={`schedule-grand-winner-line is-${grandWinner.section.toLowerCase()}`}
                key={`${grandWinner.section}-${grandWinner.winner}`}
              >
                <span className="schedule-grand-winner-label">{phase0Label(grandWinner)}:</span>{' '}
                {grandWinner.winner}
              </p>
            ))}
          </div>
        )}
      </div>
      <div className="schedule-winners">
        {winnerSections.map((section) => (
          <div className="schedule-winners-group" key={section.id}>
            <h3 className="schedule-class-label schedule-winners-group-title">
              {section.label} ({section.code})
            </h3>
            <div
              className="schedule-winners-grid"
              style={{'--winner-column-count': section.winnerTracks.length} as CSSProperties}
            >
              {section.winnerTracks.map((track, index) => (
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
    </section>
  );
};

const NEW_HOOKS = [
  / data-schedule-id="[^"]*"/g,
  / data-grand-style="[^"]*"/g,
  / data-tracks-layout="[^"]*"/g,
  / data-embed-section="schedule-winners-(grand|tracks)"/g,
];
const withoutNewHooks = (html: string) => NEW_HOOKS.reduce((text, hook) => text.replace(hook, ''), html);

const markup = (element: React.ReactElement) => {
  const {container, unmount} = render(element);
  const html = container.innerHTML;
  unmount();
  return html;
};

describe('WinnersSection with the default settings', () => {
  afterEach(cleanup);

  it.each([
    ['grand awards and track winners', winnersData(), winnerSections()],
    ['track winners only', winnersData({grand_winners: []}), winnerSections()],
    ['one class', winnersData({grand_winners: winnersData().grand_winners.slice(0, 1)}), winnerSections().slice(1, 2)],
  ])('renders the same DOM as before the settings existed: %s', (_label, data, sections) => {
    const before = markup(<Phase0WinnersSection data={data} sections={sections} />);
    const after = markup(<WinnersSection data={data} sections={sections} display={display()} />);

    expect(withoutNewHooks(after)).toBe(before);
    expect(after).not.toBe(before);
  });

  it('reads a payload without settings (an older backend) as the defaults', () => {
    const fromOldBackend = markup(<WinnersSection data={winnersData()} sections={winnerSections()} display={display(undefined)} />);
    const fromDefaults = markup(
      <WinnersSection
        data={winnersData()}
        sections={winnerSections()}
        display={display({version: 1, heading: 'Winners!', grand: {show: true, style: 'line'}})}
      />,
    );

    expect(fromOldBackend).toBe(fromDefaults);
  });
});
