import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {WinnersSection} from '@/routes/events/SchedulePage/winners/WinnersSection';
import {TEXT_SIZE_SCALE} from '@/routes/events/SchedulePage/winners/winnersModel';
import {display, winnerSections, winnersData} from './winnersFixtures';

const section = () => document.querySelector('.schedule-page-section-winners') as HTMLElement;
const grandLabels = () => [...document.querySelectorAll('.schedule-grand-winner-label')].map((node) => node.textContent);

const PARTS = ['heading', 'grand_label', 'grand_winner', 'track'];
const SIZE_HOOKS = ['headingSize', 'grandLabelSize', 'grandWinnerSize', 'trackSize'];
const SCALES = ['--winners-heading-scale', '--winners-grand-label-scale', '--winners-grand-winner-scale', '--winners-track-scale'];
const SIZE_ATTRIBUTES = / data-(?:heading|grand-label|grand-winner|track)-size="[^"]*"| style="[^"]*--winners-[^"]*"/g;
const hooks = () => SIZE_HOOKS.map((hook) => section().dataset[hook]);
const scales = () => SCALES.map((property) => section().style.getPropertyValue(property));

const sectionHtml = (raw: object) => {
  const {container, unmount} = render(
    <WinnersSection data={winnersData()} sections={winnerSections()} display={display(raw)} />,
  );
  const html = container.innerHTML;
  unmount();
  return html;
};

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

describe('WinnersSection text sizes', () => {
  afterEach(cleanup);

  it('adds no size hook and no style while every part has the default size', () => {
    const defaults = {heading: 'default', grand_label: 'default', grand_winner: 'default', track: 'default'};
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({sizes: defaults})} />);

    expect(hooks()).toEqual([undefined, undefined, undefined, undefined]);
    expect(section()).not.toHaveAttribute('style');
  });

  it.each(PARTS)('sizes %s on its own: its hook and its scale, nothing for the other parts', (part) => {
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({sizes: {[part]: 'large'}})} />);

    const index = PARTS.indexOf(part);
    expect(hooks()).toEqual(PARTS.map((_, at) => (at === index ? 'large' : undefined)));
    expect(scales()).toEqual(PARTS.map((_, at) => (at === index ? '1.25' : '')));
  });

  it('scales small to 87.5%, large to 125% and extra large to 150% of the style\'s size', () => {
    const sizes = {heading: 'small', grand_label: 'large', grand_winner: 'extra_large', track: 'default'};
    render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display({sizes})} />);

    expect(TEXT_SIZE_SCALE).toEqual({small: 0.875, default: 1, large: 1.25, extra_large: 1.5});
    expect(hooks()).toEqual(['small', 'large', 'extra_large', undefined]);
    expect(scales()).toEqual(['0.875', '1.25', '1.5', '']);
  });

  it.each(['line', 'large', 'card'])('composes with the %s style: the same markup, plus the size hooks', (style) => {
    const sizes = {heading: 'large', grand_label: 'small', grand_winner: 'extra_large', track: 'large'};
    const sized = sectionHtml({grand: {style}, sizes});

    expect(sized).toContain(`data-grand-style="${style}"`);
    expect(sized.match(SIZE_ATTRIBUTES)).toHaveLength(5);
    expect(sized.replace(SIZE_ATTRIBUTES, '')).toBe(sectionHtml({grand: {style}}));
  });
});
