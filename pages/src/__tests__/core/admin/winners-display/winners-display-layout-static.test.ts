import postcss, {type AtRule, type Container} from 'postcss';
import {describe, expect, it} from 'vitest';

import {readRepoFile} from '../../adminStatic';

/**
 * The Winners display page's layout, in the stylesheets its template loads (winners_display*.css): side by side, the
 * preview panel stays in the window while the form scrolls, and one taller than the window scrolls inside its panel;
 * stacked on a narrow screen, it sits above the form and scrolls with the page, so it never covers the form. jsdom lays
 * nothing out, so these checks read the rules.
 */
const TEMPLATE = 'src/apps/event/templates/admin/event/currentprojectschedule/winners_display.html';
const STYLESHEETS = [...readRepoFile(TEMPLATE).matchAll(/<link rel="stylesheet" href="\{% static '([^']+)' %\}/g)].map(
  ([, path]) => `src/apps/event/static/${path}`,
);

interface CssRule {
  selector: string;
  media: string;
  declarations: Record<string, string>;
}

/** The @media a rule sits in ('' outside any). */
const mediaOf = (container: Container | undefined): string => {
  for (let parent = container; parent; parent = parent.parent as Container | undefined) {
    if (parent.type === 'atrule' && (parent as AtRule).name === 'media') return (parent as AtRule).params;
  }
  return '';
};

/** Every rule of the page's stylesheets: its selector, its @media and what it sets. */
const rules: CssRule[] = STYLESHEETS.flatMap((path) => {
  const found: CssRule[] = [];
  postcss.parse(readRepoFile(path), {from: path}).walkRules((rule) => {
    const declarations: Record<string, string> = {};
    rule.walkDecls((declaration) => {
      declarations[declaration.prop] = declaration.value;
    });
    found.push({selector: rule.selector, media: mediaOf(rule.parent as Container), declarations});
  });
  return found;
});

describe('Winners display page layout', () => {
  const sticky = rules.filter((rule) => rule.declarations.position === 'sticky');

  it('keeps the preview in view beside the form, and lets one taller than the window scroll inside its panel', () => {
    expect(STYLESHEETS).toContain('src/apps/event/static/event/css/schedule_admin/winners_display_preview.css');
    // 1rem from the window's top, and at most the window's height less 1rem above and below: all of it in reach.
    expect(sticky).toEqual([
      {
        selector: '.winners-display-preview',
        media: '(min-width: 1101px)',
        declarations: {
          position: 'sticky',
          top: '1rem',
          'align-self': 'start',
          'max-height': 'calc(100vh - 2rem)',
          'overflow-y': 'auto',
          'scrollbar-gutter': 'stable',
        },
      },
    ]);
  });

  it('sticks only from where the stacked layout stops, so it never covers the form', () => {
    const stacked = rules.filter((rule) => rule.selector === '.winners-display-layout' && rule.media);
    const widest = Number(/^\(max-width: (\d+)px\)$/.exec(stacked[0]?.media ?? '')?.[1]);

    expect(stacked.map((rule) => rule.declarations['grid-template-columns'])).toEqual(['minmax(0,1fr)']);
    expect(sticky.map((rule) => rule.media)).toEqual([`(min-width: ${widest + 1}px)`]);
  });

  it('gives the page and its layout no overflow of their own, which would keep the panel from sticking', () => {
    const containers = rules.filter((rule) =>
      rule.selector.split(',').some((selector) => /\.winners-display-(page|layout)$/.test(selector.trim())),
    );
    const clipping = containers.filter((rule) =>
      Object.keys(rule.declarations).some((prop) => prop.startsWith('overflow')),
    );

    expect(containers.length).toBeGreaterThan(0);
    expect(clipping).toEqual([]);
  });
});
