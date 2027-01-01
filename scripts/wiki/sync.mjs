import { execFileSync } from 'node:child_process';
import { readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs';
import { join, posix } from 'node:path';
import { pathToFileURL } from 'node:url';
import { rewriteLinks } from './links.mjs';
import { annotateTutorialTables, applyWarningAbovePlayer, collectTutorialStaleness } from './staleness.mjs';

const generated = '<!-- Managed by the docs-to-wiki workflow. -->\n';
const summaryRe = /<!-- video-staleness-summary:start -->[\s\S]*?<!-- video-staleness-summary:end -->[ \t]*\n*/g;
const categories = new Map([
  ['architecture', 'Architecture'], ['deployment', 'Deployment'], ['operations', 'Operations'],
  ['staff', 'Staff Handbook'], ['api', 'API'], ['cms-admin', 'CMS & Admin'],
  ['integrations', 'Integrations'], ['standards', 'Standards'],
]);

function displayName(name) {
  return name.replaceAll(/(^|[-_])(\w)/g, (_, gap, letter) => (gap ? ' ' : '') + letter.toUpperCase());
}

function wikiPage(path) {
  return path.slice(0, -3).split('/').map(s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')).join('--');
}

function loadRepository(url) {
  const entries = execFileSync('git', ['ls-files', '--stage', '-z'], { encoding: 'utf8' }).split('\0').filter(Boolean);
  const files = new Set(), directories = new Set(), pages = new Map(), pageNames = new Set();
  for (const entry of entries) {
    const path = entry.slice(entry.indexOf('\t') + 1);
    files.add(path);
    for (let parent = posix.dirname(path); parent !== '.'; parent = posix.dirname(parent)) directories.add(parent);
    if (!path.startsWith('docs/') || !/\.md$/i.test(path)) continue;
    if (!entry.startsWith('100')) throw new Error('Expected a tracked Markdown file: ' + path);
    const page = wikiPage(path);
    if (pageNames.has(page)) throw new Error('Duplicate Wiki page name for ' + path + ': ' + page);
    pages.set(path, page);
    pageNames.add(page);
  }
  return { url, pages, directories, files, missing: new Set() };
}

function docTitle(source, markdown) {
  const heading = markdown.trimStart().match(/^#\s+([^\r\n]+?)\s*$/m)?.[1] ?? displayName(posix.basename(source, '.md'));
  return heading.replaceAll(/[[\]]/g, '\\$&');
}

function extractTutorialTitles(readmeMarkdown) {
  const titles = new Map();
  const body = readmeMarkdown.split('<!-- End of Wiki home introduction -->').pop();
  for (const match of body.matchAll(/\[([^\]\n]+)\]\([^)\s]*Admin-Tutorial--([a-z0-9-]+)\)/gi)) {
    if (!titles.has(match[2]) && !/follow the written steps/i.test(match[1])) titles.set(match[2], match[1]);
  }
  return titles;
}

function applySummaryBanner(markdown, staleness, url) {
  const clean = markdown.replace(summaryRe, '');
  if (!staleness?.size) return clean;
  const stale = [...staleness.values()].filter(v => v.totalBehind > 0).length;
  const total = staleness.size;
  const note = stale
    ? `**${stale} of ${total}** videos may be out of date — see the [Outdated videos review queue](${url}/wiki/Outdated-Admin-Videos) (${total - stale} up to date).`
    : `All **${total}** tutorial videos are up to date.`;
  const banner = `<!-- video-staleness-summary:start -->\n> **Tutorial currency:** ${note}\n<!-- video-staleness-summary:end -->`;
  return clean.replace(/^(## (?:Start here|The tutorials))$/m, `${banner}\n\n$1`);
}

function outdatedVideosPage(url, staleness, titles) {
  const stale = [...staleness.entries()].filter(([, s]) => s.totalBehind > 0)
    .sort((a, b) => b[1].totalBehind - a[1].totalBehind || a[0].localeCompare(b[0]));
  const total = staleness.size;
  const lines = [
    '# Admin video review queue', '',
    `[All video tutorials](${url}/wiki/Admin-Video-Tutorials) · [Admin home](${url}/wiki) · [Recording catalog](${url}/wiki/docs--admin-tutorials--readme)`, '',
    stale.length
      ? `**${stale.length} of ${total}** tutorial videos may be out of date because Admin UI or module code changed after they were recorded (**${total - stale.length}** up to date).`
      : `All **${total}** tutorial videos are up to date.`, '',
    '> **Suppressing false alarms:** Add the `wiki:no-video-impact` label to a PR (or `[wiki:no-video-impact]` in its commit/PR description), or set `baseline` / `ignorePrs` in [`scripts/wiki/tutorials.json`](' + url + '/blob/main/scripts/wiki/tutorials.json).', '',
  ];
  if (stale.length) {
    lines.push('| Tutorial | Modules | Behind | Most recent PR |', '| --- | --- | ---: | --- |');
    for (const [slug, status] of stale) {
      const title = (titles.get(slug) ?? displayName(slug)).replaceAll('|', '\\|');
      const mods = status.apps.map(a => `\`${a}\``).join(', ');
      const latest = status.recentPrs[0];
      const latestLink = latest ? `[${latest.label}](${latest.url}) (${latest.date})` : '—';
      lines.push(`| [${title}](${url}/wiki/Admin-Tutorial--${slug}) | ${mods} | ⚠️ ${status.totalBehind} PR${status.totalBehind === 1 ? '' : 's'} | ${latestLink} |`);
    }
    lines.push('');
  }
  return generated + lines.join('\n');
}

function homePage(url, groups, intro, hasTutorials) {
  const queueLink = hasTutorials ? ` · [Review queue](${url}/wiki/Outdated-Admin-Videos)` : '';
  const lines = intro ? [
    intro, '',
    '## Staff Handbook', '', ...(groups.get('staff') ?? []), '',
    '## Admin Tutorials', '',
    `[All video tutorials](${url}/wiki/Admin-Video-Tutorials) · [Recording catalog](${url}/wiki/docs--admin-tutorials--readme)${queueLink}`, '',
    ...groups.get('admin-tutorials').filter(link => !link.includes('/wiki/docs--admin-tutorials--readme)')),
    '## Technical reference', '',
    '<details>', '<summary>Architecture, deployment, operations and API documentation</summary>', '',
  ] : [
    'Documentation for the Innovate To Grow website at the UC Merced School of Engineering.', '',
    `These pages are published from [the repository documentation](${url}/tree/main/docs).`,
    'To update a page, edit its source Markdown file in the repository.', '',
  ];
  for (const category of new Set([...categories.keys(), ...groups.keys()])) {
    if (!groups.has(category) || (intro && (category === 'staff' || category === 'admin-tutorials'))) continue;
    lines.push('## ' + (categories.get(category) ?? displayName(category)), '', ...groups.get(category), '');
  }
  lines.push(`[Project README](${url}/blob/main/README.md)`, '');
  if (intro) lines.push('</details>', '');
  return generated + lines.join('\n');
}

function renderPages(repository, staleness) {
  const results = new Map(), groups = new Map();
  let intro, tutorialTitles = new Map();
  for (const [source, page] of repository.pages) {
    const markdown = readFileSync(source, 'utf8');
    let rendered = rewriteLinks(markdown, source, repository);
    if (source === 'docs/admin-tutorials/README.md') {
      tutorialTitles = extractTutorialTitles(markdown);
      rendered = applyWarningAbovePlayer(rendered, staleness.get('tour-of-the-admin'));
      const boundary = rendered.indexOf('<!-- End of Wiki home introduction -->');
      if (boundary > 0) intro = rendered.slice(0, boundary).trim();
      rendered = annotateTutorialTables(applySummaryBanner(rendered, staleness, repository.url), staleness);
    }
    results.set(page + '.md', generated + rendered);
    const category = source.split('/')[2] ? source.split('/')[1] : 'General';
    const links = groups.get(category) ?? [];
    const link = '- [' + docTitle(source, markdown) + '](' + repository.url + '/wiki/' + page + ')';
    if (posix.dirname(source) === 'docs/' + category && /\/(index|readme)\.md$/i.test(source)) links.unshift(link);
    else links.push(link);
    groups.set(category, links);
  }
  results.set('Home.md', homePage(repository.url, groups, intro, staleness.size > 0));
  if (staleness.size) results.set('Outdated-Admin-Videos.md', outdatedVideosPage(repository.url, staleness, tutorialTitles));
  return results;
}

function updateTutorialPages(wikiDirectory, existing, staleness, repositoryUrl) {
  for (const entry of existing) {
    if (!entry.isFile()) continue;
    const filePath = join(wikiDirectory, entry.name);
    const slug = entry.name.match(/^Admin-Tutorial--(.+)\.md$/)?.[1];
    if (entry.name !== 'Admin-Video-Tutorials.md' && !(slug && staleness.has(slug))) continue;
    const current = readFileSync(filePath, 'utf8');
    const updated = entry.name === 'Admin-Video-Tutorials.md'
      ? annotateTutorialTables(applySummaryBanner(current, staleness, repositoryUrl), staleness)
      : applyWarningAbovePlayer(current, staleness.get(slug));
    if (updated !== current) writeFileSync(filePath, updated);
  }
}

function updateWiki(wikiDirectory, results, staleness, repositoryUrl) {
  const existing = readdirSync(wikiDirectory, { withFileTypes: true });
  const managed = new Set(existing
    .filter(e => e.isFile() && (/^docs--.*\.md$/.test(e.name) || e.name === 'Outdated-Admin-Videos.md'))
    .filter(e => readFileSync(join(wikiDirectory, e.name), 'utf8').startsWith(generated)).map(e => e.name));
  for (const entry of existing) {
    if (results.has(entry.name) && (!entry.isFile() || (entry.name !== 'Home.md' && !managed.has(entry.name)))) {
      throw new Error('Wiki page conflicts with a generated page: ' + entry.name);
    }
  }
  for (const [filename, markdown] of results) writeFileSync(join(wikiDirectory, filename), markdown);
  for (const stale of managed) if (!results.has(stale)) unlinkSync(join(wikiDirectory, stale));
  updateTutorialPages(wikiDirectory, existing, staleness, repositoryUrl);
}

export function syncWiki(wikiDirectory, repositoryUrl, stalenessOptions = {}) {
  const repository = loadRepository(repositoryUrl);
  const staleness = collectTutorialStaleness(repositoryUrl, stalenessOptions);
  const results = renderPages(repository, staleness);
  if (repository.missing.size) throw new Error('Broken repository links in docs/:\n' + [...repository.missing].join('\n'));
  updateWiki(wikiDirectory, results, staleness, repositoryUrl);
  return repository.pages.size;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const [, , wikiDirectory, repositoryUrl] = process.argv;
  if (!wikiDirectory || !repositoryUrl) throw new Error('Usage: node sync.mjs <wiki checkout> <repository URL>');
  console.log('Prepared the Wiki home page and ' + syncWiki(wikiDirectory, repositoryUrl) + ' documentation pages.');
}
