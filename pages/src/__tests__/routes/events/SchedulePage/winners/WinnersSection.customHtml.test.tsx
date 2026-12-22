import {cleanup, render} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {WINNERS_CUSTOM_HTML_POSITIONS} from '@/features/events/api';
import {WinnersSection} from '@/routes/events/SchedulePage/winners/WinnersSection';
import {display, winnerSections, winnersData} from './winnersFixtures';

const block = (position: string, text: string, fields: Record<string, unknown> = {}) => ({
  id: text.replace(/\W+/g, '-'),
  position,
  html: `<p>${text}</p>`,
  enabled: true,
  ...fields,
});

/** One block at each position, named after it. */
const ONE_EACH = WINNERS_CUSTOM_HTML_POSITIONS.map((position) => block(position, position));

/** The section's parts and custom HTML blocks, in page order. */
function pageOrder(): string[] {
  const parts = document.querySelectorAll(
    '.schedule-page-section-winners h2, [data-embed-section="schedule-winners-grand"], ' +
      '[data-embed-section="schedule-winners-tracks"], .schedule-winners-custom-block',
  );
  return [...parts].map((node) => {
    if (node.tagName === 'H2') return 'HEADING';
    if (node.matches('[data-embed-section="schedule-winners-grand"]')) return 'GRAND';
    if (node.matches('[data-embed-section="schedule-winners-tracks"]')) return 'TRACKS';
    return node.textContent ?? '';
  });
}

const renderWith = (raw: Record<string, unknown>) =>
  render(<WinnersSection data={winnersData()} sections={winnerSections()} display={display(raw)} />);

describe('WinnersSection custom HTML', () => {
  afterEach(cleanup);

  it('renders each block at its position around the heading, the grand awards and the track winners', () => {
    renderWith({custom_html: [...ONE_EACH].reverse()});

    expect(pageOrder()).toEqual([
      'before_heading',
      'HEADING',
      'after_heading',
      'GRAND',
      'after_grand_awards',
      'between_grand_and_tracks',
      'TRACKS',
      'after_track_winners',
      'end_of_section',
    ]);
    const hero = document.querySelector('.schedule-winners-hero') as HTMLElement;
    expect([...hero.querySelectorAll('[data-custom-html-position]')].map((node) => node.getAttribute('data-custom-html-position')))
      .toEqual(['after_heading', 'after_grand_awards']);
  });

  it('keeps the list order of blocks that share a position', () => {
    renderWith({custom_html: [block('after_heading', 'First'), block('end_of_section', 'Last'), block('after_heading', 'Second')]});

    expect(pageOrder()).toEqual(['HEADING', 'First', 'Second', 'GRAND', 'TRACKS', 'Last']);
    expect(document.querySelectorAll('[data-custom-html-position="after_heading"] > .schedule-winners-custom-block')).toHaveLength(2);
  });

  it('keeps blocks next to a hidden part in their order among the parts that are shown', () => {
    renderWith({grand: {show: false}, custom_html: ONE_EACH});
    expect(pageOrder()).toEqual([
      'before_heading',
      'HEADING',
      'after_heading',
      'after_grand_awards',
      'between_grand_and_tracks',
      'TRACKS',
      'after_track_winners',
      'end_of_section',
    ]);
    cleanup();

    renderWith({tracks: {show: false}, custom_html: ONE_EACH});
    expect(pageOrder()).toEqual([
      'before_heading',
      'HEADING',
      'after_heading',
      'GRAND',
      'after_grand_awards',
      'between_grand_and_tracks',
      'after_track_winners',
      'end_of_section',
    ]);
  });

  it('leaves out switched-off and blank blocks, and adds nothing without blocks', () => {
    renderWith({
      custom_html: [
        block('after_heading', 'Off', {enabled: false}),
        block('end_of_section', 'Blank', {html: '  \n '}),
        block('end_of_section', 'Shown'),
      ],
    });
    expect(pageOrder()).toEqual(['HEADING', 'GRAND', 'TRACKS', 'Shown']);
    expect(document.querySelectorAll('.schedule-winners-custom')).toHaveLength(1);
    cleanup();

    renderWith({});
    expect(document.querySelector('.schedule-winners-custom')).toBeNull();
  });

  it('sanitizes the HTML again in the browser and keeps the formatting', () => {
    const html =
      '<div class="itg-well schedule-winners-custom-center"><p><strong>Thanks</strong> ' +
      '<a href="/acknowledgement">sponsors</a></p></div><img src="x" onerror="alert(1)">' +
      '<a href="javascript:alert(1)">bad link</a><script>window.hacked = true</script>';

    renderWith({custom_html: [block('after_heading', 'unused', {html})]});

    const rendered = document.querySelector('.schedule-winners-custom-block') as HTMLElement;
    expect(rendered.querySelector('.itg-well.schedule-winners-custom-center strong')).toHaveTextContent('Thanks');
    expect(rendered.querySelector('a[href="/acknowledgement"]')).toHaveTextContent('sponsors');
    expect(rendered.querySelector('script')).toBeNull();
    expect(rendered.querySelector('img')).not.toHaveAttribute('onerror');
    expect(rendered.innerHTML).not.toContain('javascript:');
  });
});
