import {cleanup, render} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {WINNERS_CUSTOM_HTML_POSITIONS} from '@/features/events/api';
import {WinnersSection} from '@/routes/events/SchedulePage/winners/WinnersSection';
import type {WinnersData} from '@/routes/events/SchedulePage/winners/winnersModel';
import {display, winnerSections, winnersData} from '../winners/winnersFixtures';

/** The synced info in custom HTML blocks as the winners section renders it, for visitors and in the preview alike. */
const block = (position: string, html: string) => ({id: position, position, html, enabled: true});

// Two of the admin page's Start from an example choices (src/apps/event/services/schedule_display/examples.py).
const BANNER = `<div class="schedule-winners-custom-banner">
  <h2>Congratulations to {{winner 1}}!</h2>
  <p>Winner of the {{award 1}} at the {{event_name}}.</p>
</div>`;
const SPOTLIGHT = `<div class="schedule-winners-custom-card">
  <p class="schedule-winners-custom-eyebrow">{{award 1}}</p>
  <h3>{{winner 1 name}}</h3>
  <p>Congratulations from everyone at the {{event_name}}!</p>
</div>`;

const renderWith = (raw: Record<string, unknown>, data: WinnersData = winnersData()) =>
  render(<WinnersSection data={data} sections={winnerSections()} display={display(raw)} />);
const blockTexts = () =>
  [...document.querySelectorAll('.schedule-winners-custom-block')].map((node) => node.textContent?.trim());

describe('WinnersSection synced info', () => {
  afterEach(cleanup);

  it('fills synced info at every position', () => {
    renderWith({
      custom_html: WINNERS_CUSTOM_HTML_POSITIONS.map((position) => block(position, `<p>${position}: {{winner 1 name}}</p>`)),
    });

    expect(blockTexts()).toEqual(WINNERS_CUSTOM_HTML_POSITIONS.map((position) => `${position}: Once Upon a Spine`));
  });

  it('renders the examples with the winners filled in', () => {
    renderWith({custom_html: [block('after_heading', BANNER), block('end_of_section', SPOTLIGHT)]});

    const banner = document.querySelector('.schedule-winners-custom-banner') as HTMLElement;
    expect(banner.querySelector('h2')).toHaveTextContent('Congratulations to CAP-202: Once Upon a Spine!');
    expect(banner.querySelector('p')).toHaveTextContent('Winner of the TriCal Engineering Award at the 2026 Fall I2G Event.');
    const card = document.querySelector('.schedule-winners-custom-card') as HTMLElement;
    expect(card.querySelector('.schedule-winners-custom-eyebrow')).toHaveTextContent('TriCal Engineering Award');
    expect(card.querySelector('h3')).toHaveTextContent(/^Once Upon a Spine$/);
  });

  it('uses the settings it renders: a typed award label and heading', () => {
    renderWith({heading: 'Champions', award_labels: {CAP: 'Grand Prize'}, custom_html: [block('end_of_section', '<p>{{heading}} {{award 1}}</p>')]});

    expect(blockTexts()).toEqual(['Champions Grand Prize']);
  });

  it('keeps a value as text: markup in a winner never becomes HTML', () => {
    const winner = '<img src=x onerror="window.hacked=1">Team <b>Bold</b>';
    const data = winnersData({grand_winners: [{section: 'CAP', winner, award: ''}]});

    renderWith({custom_html: [block('end_of_section', '<p class="name" title="{{winner 1}}">{{winner 1}}</p>')]}, data);

    const name = document.querySelector('.schedule-winners-custom-block .name') as HTMLElement;
    expect(name.textContent).toBe(winner);
    expect(name.getAttribute('title')).toBe(winner);
    expect(name.querySelector('img, b')).toBeNull();
  });

  it('still sanitizes what synced info makes: a javascript: link loses its address', () => {
    const data = winnersData({event: {id: 'schedule-fall', name: 'javascript:alert(1)'}});

    renderWith({custom_html: [block('end_of_section', '<a href="{{event_name}}">The event</a>')]}, data);

    const link = document.querySelector('.schedule-winners-custom-block a') as HTMLElement;
    expect(link).toHaveTextContent('The event');
    expect(link).not.toHaveAttribute('href');
  });

  it('shows nothing for synced info that matches nothing, with no warning for visitors', () => {
    renderWith({custom_html: [block('end_of_section', '<p>A{{winner 9}}B{{typo}}C</p>')]});

    expect(blockTexts()).toEqual(['ABC']);
    expect(document.querySelector('[data-preview-warning]')).toBeNull();
  });
});
