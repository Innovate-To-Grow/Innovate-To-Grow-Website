// /schedule's winners section in each grand-award style an event can choose on its Winners display page: at 1400px
// and 390px the awards keep their sizes and colours and WCAG AA contrast, long names wrap inside the section, custom
// HTML blocks show at their positions, and the admin's /_winners-preview renders the same section, alone, from a
// posted message.
import AxeBuilder from '@axe-core/playwright';
import type {Page} from '@playwright/test';

import type {GrandAwardStyle, WinnersCustomHtmlBlock} from '../../src/features/events/api';
import {mockSchedule, schedulePayload, scheduleSection, scheduleTrack} from '../helpers';
import {test, expect} from '../helpers/fixtures';

// One live winning project's title is about this long (the design's Appendix C).
const LONG = 'CSE-420: No Edge Left Behind, controlled benchmark comparing genealogy reconstruction methods';
const GRAND = [
  {section: 'CAP', winner: 'CAP-202: Once Upon a Spine', award: 'TriCal Engineering Award'},
  {section: 'CSE', winner: LONG, award: 'TriCal Software Award'},
  {section: 'CEE', winner: 'CEE-301: Water Watchers', award: ''},
];

// The admin page's example as the API sends it: sanitized, its comments gone.
const EXAMPLE = `<div class="itg-well schedule-winners-custom-center">
  <p><strong>Thank you to our sponsors and judges!</strong></p>
  <p>Their support makes these awards possible.
    <a href="/acknowledgement">Meet our partners and sponsors</a></p>
</div>`;

function payload(style: GrandAwardStyle, customHtml: WinnersCustomHtmlBlock[] = []) {
  return schedulePayload({
    show_winners: true,
    grand_winners: GRAND,
    winners_display: {
      version: 1,
      heading: 'Winners!',
      show_event_name: true,
      grand: {show: true, style},
      award_labels: {},
      tracks: {show: true},
      custom_html: customHtml,
    },
    sections: [
      scheduleSection({
        id: 'section-cap',
        code: 'CAP',
        label: 'Engineering Capstone',
        tracks: [scheduleTrack({id: 'track-1', track_number: 1, topic: 'Mechanics', winner: 'CAP-203: Power Aspire', slots: []})],
      }),
    ],
  });
}

async function openSchedule(page: Page, width: number, style: GrandAwardStyle) {
  await page.setViewportSize({width, height: 900});
  await mockSchedule(page, payload(style));
  await page.goto('/schedule', {waitUntil: 'networkidle'});
  await expect(page.locator('.schedule-page-section-winners')).toHaveAttribute('data-grand-style', style);
}

/** The grand awards' team text: its size and colours, and whether any of it runs past its box or the page. */
function grandAwards(page: Page, style: GrandAwardStyle) {
  const selector = style === 'card' ? '.schedule-grand-winner-card' : '.schedule-grand-winner-line';
  return page.locator(selector).evaluateAll((nodes, card) =>
    nodes.map((node) => {
      const text = (card ? node.querySelector('.schedule-grand-winner-name') : node) as HTMLElement;
      const range = document.createRange();
      range.selectNodeContents(text);
      const box = node.getBoundingClientRect();
      return {
        fontSize: parseFloat(getComputedStyle(text).fontSize),
        color: getComputedStyle(text).color,
        background: getComputedStyle(node).backgroundColor,
        rule: getComputedStyle(node).borderBottomColor,
        overflows: range.getBoundingClientRect().right > box.right + 0.5 || box.right > window.innerWidth,
      };
    }),
  style === 'card');
}

const SIZES: Record<GrandAwardStyle, Record<number, number>> = {
  line: {1400: 16, 390: 16},
  large: {1400: 20, 390: 18},
  card: {1400: 26, 390: 22},
};
const NAVY = 'rgb(15, 45, 82)';

for (const width of [1400, 390]) {
  for (const style of ['line', 'large', 'card'] as const) {
    test(`the ${style} style keeps its size, wraps long names and meets WCAG AA at ${width}px`, async ({page}) => {
      await openSchedule(page, width, style);

      const awards = await grandAwards(page, style);
      expect(awards).toHaveLength(3);
      expect(awards.map((award) => award.fontSize)).toEqual([SIZES[style][width], SIZES[style][width], SIZES[style][width]]);
      expect(awards.filter((award) => award.overflows)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

      const results = await new AxeBuilder({page}).include('.schedule-page-section-winners').withRules(['color-contrast']).analyze();
      expect(results.violations).toEqual([]);
    });
  }
}

test('the large style draws a rule in each class colour under navy text', async ({page}) => {
  await openSchedule(page, 1400, 'large');

  const [cap, cse, cee] = await grandAwards(page, 'large');
  expect([cap.color, cse.color, cee.color]).toEqual([NAVY, NAVY, NAVY]);
  expect([cap.rule, cse.rule, cee.rule]).toEqual(['rgb(219, 170, 0)', NAVY, 'rgb(153, 217, 217)']);
});

test('the card style gives CAP a cream card, CSE a navy one with gold text and other classes teal', async ({page}) => {
  await openSchedule(page, 1400, 'card');

  const [cap, cse, cee] = await grandAwards(page, 'card');
  expect([cap.background, cap.color]).toEqual(['rgb(255, 246, 219)', NAVY]);
  expect([cse.background, cse.color]).toEqual([NAVY, 'rgb(255, 191, 60)']);
  expect(cee.color).toBe(NAVY);
  await expect(page.locator('.schedule-grand-winner-card.is-cap .schedule-grand-winner-label')).toHaveText(
    'TriCal Engineering Award',
  );
});

test('custom HTML blocks show at their positions, styled by class, within the page width', async ({page}) => {
  await page.setViewportSize({width: 390, height: 900});
  await mockSchedule(page, payload('line', [
    {id: 'top', position: 'before_heading', html: '<p>Congratulations to every team!</p>', enabled: true},
    {id: 'thanks', position: 'end_of_section', html: EXAMPLE, enabled: true},
  ]));
  await page.goto('/schedule', {waitUntil: 'networkidle'});

  const section = page.locator('.schedule-page-section-winners');
  await expect(section.locator(':scope > :first-child')).toHaveAttribute('data-custom-html-position', 'before_heading');
  await expect(section.locator(':scope > :last-child')).toHaveAttribute('data-custom-html-position', 'end_of_section');
  const box = section.locator('.itg-well.schedule-winners-custom-center');
  await expect(box).toContainText('Thank you to our sponsors and judges!');
  await expect(box).toHaveCSS('text-align', 'center');
  await expect(box.getByRole('link', {name: 'Meet our partners and sponsors'})).toHaveAttribute('href', '/acknowledgement');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const results = await new AxeBuilder({page}).include('.schedule-page-section-winners').withRules(['color-contrast']).analyze();
  expect(results.violations).toEqual([]);
});

test('the admin preview page renders the posted section alone and stays out of search indexes', async ({page}) => {
  await page.setViewportSize({width: 390, height: 900});
  await page.goto('/_winners-preview?nonce=e2e-nonce', {waitUntil: 'networkidle'});
  await expect(page.getByRole('status')).toHaveText('Waiting for the winners…');

  // Opened directly, the page is its own parent: a message it posts to itself passes the parent checks.
  const {event, grand_winners, sections, winners_display} = payload('card');
  await page.evaluate(
    (data) => window.postMessage({type: 'schedule-winners-preview', nonce: 'e2e-nonce', seq: 1, payload: data, context: {}}, '*'),
    {event, show_winners: false, grand_winners, sections, winners_display},
  );

  await expect(page.locator('.schedule-grand-winner-card.is-cse')).toContainText(LONG);
  await expect(page.locator('.schedule-winners-preview-banner')).toContainText('Show winners is off');
  await expect(page.locator('.app-layout')).toHaveCount(0);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex');
});
