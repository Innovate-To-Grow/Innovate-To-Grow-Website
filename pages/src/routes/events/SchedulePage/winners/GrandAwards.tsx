import type {WinnersDisplay} from '@/features/events/api';
import {awardLabel, type GrandWinner} from './winnersModel';

interface GrandAwardsProps {
  grandWinners: GrandWinner[];
  display: WinnersDisplay;
}

/**
 * The grand awards in the event's style. "line" (today's look) and "large" share one line per award, which
 * scheduleWinnersGrand.css enlarges for "large"; "card" puts each award on its own card, its label above the team.
 */
export const GrandAwards = ({grandWinners, display}: GrandAwardsProps) => (
  <div className="schedule-grand-winners" data-embed-section="schedule-winners-grand">
    {grandWinners.map((grandWinner, index) => {
      const key = `${index}-${grandWinner.section}-${grandWinner.winner}`;
      const classCode = grandWinner.section.toLowerCase();
      const label = awardLabel(grandWinner, display);
      if (display.grand.style === 'card') {
        return (
          <div className={`schedule-grand-winner-card is-${classCode}`} key={key}>
            <p className="schedule-grand-winner-label">{label}</p>
            <p className="schedule-grand-winner-name">{grandWinner.winner}</p>
          </div>
        );
      }
      return (
        <p className={`schedule-grand-winner-line is-${classCode}`} key={key}>
          <span className="schedule-grand-winner-label">{label}:</span> {grandWinner.winner}
        </p>
      );
    })}
  </div>
);
