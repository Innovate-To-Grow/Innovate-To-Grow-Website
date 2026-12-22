/// <reference types="node" />

import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

import postcss, {type AtRule, type Container, type Root} from 'postcss';
import {describe, expect, it} from 'vitest';

// The winners section's text sizes (Winners display page → Text sizes) live in scheduleWinnersSizes.css: each rule
// multiplies the size the page and the grand-award style give a part by that part's factor. These checks keep every
// rule behind a size hook, so the default sizes are the original look, and keep the base sizes it repeats in step with
// the rules it scales.

const SRC_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const STYLES = 'routes/events/SchedulePage/styles';
const PAGE = 'styles/contract/global/page.css';
const PHONES = 'styles/contract/global/phones.css';
const WINNERS = `${STYLES}/scheduleWinners.css`;
const GRAND = `${STYLES}/scheduleWinnersGrand.css`;
const SECTIONS = `${STYLES}/scheduleSections.css`;

const parse = (path: string): Root => postcss.parse(readFileSync(resolve(SRC_DIR, path), 'utf8'), {from: path});

/** The @media a rule sits in ('' outside any), ignoring the cascade layer every file wraps itself in. */
const mediaOf = (container: Container | undefined): string => {
  for (let parent = container; parent; parent = parent.parent as Container | undefined) {
    if (parent.type === 'atrule' && (parent as AtRule).name === 'media') return (parent as AtRule).params;
  }
  return '';
};

interface CssRule {
  selector: string;
  media: string;
  fontSize: string;
}

/** A file's rules: the selector with its whitespace collapsed, its @media and the font size it sets ('' for none). */
const rulesOf = (path: string): CssRule[] => {
  const rules: CssRule[] = [];
  parse(path).walkRules((rule) => {
    let fontSize = '';
    rule.walkDecls('font-size', (declaration) => {
      fontSize = declaration.value;
    });
    rules.push({selector: rule.selector.replace(/\s+/g, ' '), media: mediaOf(rule.parent as Container), fontSize});
  });
  return rules;
};

const sizeRules = rulesOf(`${STYLES}/scheduleWinnersSizes.css`);

/** What a sizes rule multiplies: BASE in `calc(BASE * var(--winners-<part>-scale, 1))`. */
const scaledBase = (selector: string, media: string) => {
  const found = sizeRules.filter(
    (rule) => rule.selector === `.schedule-page-section-winners${selector}` && rule.media === media && rule.fontSize,
  );
  return found.length === 1 ? found[0].fontSize.match(/^calc\((.+) \* var\(--winners-[a-z-]+-scale, 1\)\)$/)?.[1] : '';
};

/** The font size a file gives `selector` (one selector of a rule's list) in `media`: the last rule wins. */
const fontSizeOf = (path: string, selector: string, media: string) =>
  rulesOf(path)
    .filter((rule) => rule.media === media && rule.fontSize)
    .filter((rule) => rule.selector.split(',').map((item) => item.trim()).includes(selector))
    .at(-1)?.fontSize;

const LARGE = "[data-grand-style='large'][data-grand-winner-size] .schedule-grand-winner-line";
const TRACK = '[data-track-size] :is(.schedule-winners-group-title, .schedule-winner-track, .schedule-winner-name)';

describe('winners text sizes stylesheet', () => {
  it('styles nothing without a size hook, so the default sizes keep the original look', () => {
    expect(sizeRules.length).toBeGreaterThan(0);
    expect(sizeRules.filter((rule) => !/\[data-[a-z-]+-size\]/.test(rule.selector))).toEqual([]);
  });

  it.each([
    ['heading', '--winners-heading-scale', ['.schedule-winners-title']],
    ['grand-label', '--winners-grand-label-scale', ['.schedule-grand-winner-label']],
    ['grand-winner', '--winners-grand-winner-scale', ['.schedule-grand-winner-line', '.schedule-grand-winner-name']],
    [
      'track',
      '--winners-track-scale',
      ['.schedule-winners-group-title', '.schedule-winner-track', '.schedule-winner-topic', '.schedule-winner-name'],
    ],
  ])('scales each %s element under its own hook, by its own factor', (hook, scale, classNames) => {
    const scaled = sizeRules.filter(
      (rule) => rule.selector.includes(`[data-${hook}-size]`) && rule.fontSize.includes(`var(${scale}, 1)`),
    );

    expect(classNames.filter((className) => !scaled.some((rule) => rule.selector.includes(className)))).toEqual([]);
  });

  it.each([
    ['[data-heading-size] .schedule-winners-title', '', PAGE, '.itg-section-title', 'var(--itg-font-size-h2)'],
    [
      '[data-heading-size] .schedule-winners-title',
      '(max-width: 768px)',
      PHONES,
      '.itg-section-title',
      'var(--itg-font-size-h2-mobile)',
    ],
    ['[data-grand-winner-size] .schedule-grand-winner-line', '', WINNERS, '.schedule-grand-winner-line', 'var(--itg-font-size-body)'],
    [LARGE, '', GRAND, "[data-grand-style='large'] .schedule-grand-winner-line", '1.25rem'],
    [LARGE, '(max-width: 720px)', GRAND, "[data-grand-style='large'] .schedule-grand-winner-line", '1.125rem'],
    [
      '[data-grand-label-size] .schedule-grand-winner-card .schedule-grand-winner-label',
      '',
      GRAND,
      '.schedule-grand-winner-card .schedule-grand-winner-label',
      'var(--itg-font-size-small)',
    ],
    [
      '[data-grand-winner-size] .schedule-grand-winner-card .schedule-grand-winner-name',
      '',
      GRAND,
      '.schedule-grand-winner-name',
      'clamp(1.375rem, 1.2rem + 0.6vw, 1.625rem)',
    ],
    [TRACK, '', SECTIONS, '.schedule-class-label', 'var(--itg-font-size-body)'],
    [TRACK, '', WINNERS, '.schedule-winner-track', 'var(--itg-font-size-body)'],
    [TRACK, '', WINNERS, '.schedule-winner-name', 'var(--itg-font-size-body)'],
    ['[data-track-size] .schedule-winner-topic', '', WINNERS, '.schedule-winner-topic', 'var(--itg-font-size-small)'],
  ])('%s %s scales the size %s gives %s: %s', (scaled, media, file, original, base) => {
    expect([scaledBase(scaled, media), fontSizeOf(file, original, media)]).toEqual([base, base]);
  });
});
