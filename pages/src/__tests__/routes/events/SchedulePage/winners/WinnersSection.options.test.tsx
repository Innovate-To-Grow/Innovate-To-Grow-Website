import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {WinnersSection} from '@/routes/events/SchedulePage/winners/WinnersSection';
import {display, winnerSections, winnersData} from './winnersFixtures';

const section = () => document.querySelector('.schedule-page-section-winners') as HTMLElement;
const grandLabels = () => [...document.querySelectorAll('.schedule-grand-winner-label')].map((node) => node.textContent);

describe('WinnersSection settings', () => {
  afterEach(cleanup);

  it('carries stable hooks for custom CSS', () => {
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({grand: {style: 'card'}})} />);

    expect(section().dataset).toMatchObject({
      embedSection: 'schedule-winners',
      scheduleId: 'schedule-fall',
      grandStyle: 'card',
      tracksLayout: 'grid',
    });
    expect(section().querySelector('[data-embed-section="schedule-winners-grand"]')).toHaveClass('schedule-grand-winners');
    expect(section().querySelector('[data-embed-section="schedule-winners-tracks"]')).toHaveClass('schedule-winners');
  });

  it('shows the heading and, unless switched off, the event name after it', () => {
    const {rerender} = render(
      <WinnersSection data={winnersData()} sections={winnerSections()} display={display({heading: 'Champions'})} />,
    );
    expect(screen.getByRole('heading', {level: 2})).toHaveTextContent(/^Champions 2026 Fall I2G Event$/);

    rerender(
      <WinnersSection
        data={winnersData()}
        sections={winnerSections()}
        display={display({heading: 'Champions', show_event_name: false})}
      />,
    );
    expect(screen.getByRole('heading', {level: 2})).toHaveTextContent(/^Champions$/);
    expect(document.querySelector('.schedule-winners-title-event')).toBeNull();
  });

  it('labels each award: typed here, else the sheet, else the neutral default', () => {
    render(
      <WinnersSection
        data={winnersData()}
        sections={winnerSections()}
        display={display({award_labels: {cse: 'Software Prize'}})}
      />,
    );

    expect(grandLabels()).toEqual(['TriCal Engineering Award:', 'Software Prize:', 'Grand Award:']);
  });

  it('a typed label beats the sheet\'s', () => {
    render(
      <WinnersSection data={winnersData()} sections={winnerSections()} display={display({award_labels: {CAP: 'Typed'}})} />,
    );

    expect(grandLabels()[0]).toBe('Typed:');
  });

  it('draws "large" as today\'s line markup, which its CSS enlarges', () => {
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({grand: {style: 'large'}})} />);

    expect(section().dataset.grandStyle).toBe('large');
    expect(document.querySelectorAll('p.schedule-grand-winner-line')).toHaveLength(3);
    expect(document.querySelector('.schedule-grand-winner-card')).toBeNull();
  });

  it('draws "card" as one card per award, its label above the team', () => {
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({grand: {style: 'card'}})} />);

    const cards = [...document.querySelectorAll('.schedule-grand-winner-card')];
    expect(cards.map((card) => card.className)).toEqual([
      'schedule-grand-winner-card is-cap',
      'schedule-grand-winner-card is-cse',
      'schedule-grand-winner-card is-xyz',
    ]);
    expect(cards[0].querySelector('.schedule-grand-winner-label')).toHaveTextContent(/^TriCal Engineering Award$/);
    expect(cards[0].querySelector('.schedule-grand-winner-name')).toHaveTextContent(/^CAP-202: Once Upon a Spine$/);
    expect(document.querySelector('.schedule-grand-winner-line')).toBeNull();
  });

  it('can leave out the grand awards or the track winners', () => {
    const {rerender} = render(
      <WinnersSection data={winnersData()} sections={winnerSections()} display={display({grand: {show: false}})} />,
    );
    expect(document.querySelector('.schedule-grand-winners')).toBeNull();
    expect(screen.getByText('CAP-203: Power Aspire')).toBeInTheDocument();

    rerender(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({tracks: {show: false}})} />);
    expect(document.querySelector('.schedule-winners')).toBeNull();
    expect(screen.getByText('CAP-202: Once Upon a Spine')).toBeInTheDocument();
  });

  it('lists only the classes and tracks that have a winner', () => {
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display()} />);

    expect(screen.getAllByRole('heading', {level: 3}).map((heading) => heading.textContent)).toEqual([
      'Engineering Capstone (CAP)',
      'Software Engineering (CSE)',
    ]);
    expect([...document.querySelectorAll('.schedule-winner-track')].map((node) => node.textContent)).toEqual([
      'Track 1',
      'Track 3',
      'Track 5',
    ]);
  });
});
