import { execFileSync } from 'node:child_process';
import { readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs';
import { join, posix } from 'node:path';
import { pathToFileURL } from 'node:url';
import { rewriteLinks } from './links.mjs';
import { annotateTutorialTables, applyWarningAbovePlayer, collectTutorialStaleness } from './staleness.mjs';

const generated = '<!-- Managed by the docs-to-wiki workflow. -->\n';
const categories = new Map([
  ['architecture', 'Architecture'],
  ['deployment', 'Deployment'],
  ['operations', 'Operations'],
  ['staff', 'Staff Handbook'],
  ['api', 'API'],
  ['cms-admin', 'CMS & Admin'],
  ['integrations', 'Integrations'],
  ['standards', 'Standards'],
]);

function displayName(name) {
  return name.replaceAll(/(^|[-_])(\w)/g, (_, gap, letter) => (gap ? ' ' : '') + letter.toUpperCase());
}

function wikiPage(path) {
  return path.slice(0, -3).split('/').map(segment => (
    segment.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
  )).join('--');
}

function loadRepository(url) {
  const entries = execFileSync('git', ['ls-files', '--stage', '-z'], { encoding: 'utf8' })
    .split('\0').filter(Boolean);
  const files = new Set();
  const directories = new Set();
  const pages = new Map();
  const pageNames = new Set();
  for (const entry of entries) {
    const separator = entry.indexOf('\t');
    const path = entry.slice(separator + 1);
    files.add(path);
    for (let parent = posix.dirname(path); parent !== '.'; parent = posix.dirname(parent)) {
      directories.add(parent);
    }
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

function homePage(url, groups, intro) {
  const lines = intro ? [
    intro, '',
    '## Staff Handbook', '', ...(groups.get('staff') ?? []), '',
    '## Admin Tutorials', '',
    '[All video tutorials](' + url + '/wiki/Admin-Video-Tutorials) · ' +
      '[Recording catalog](' + url + '/wiki/docs--admin-tutorials--readme)', '',
    ...groups.get('admin-tutorials').filter(link => !link.includes('/wiki/docs--admin-tutorials--readme)')),
    '## Technical reference', '',
    '<details>', '<summary>Architecture, deployment, operations and API documentation</summary>', '',
  ] : [
    'Documentation for the Innovate To Grow website at the UC Merced School of Engineering.',
    '',
    'These pages are published from [the repository documentation](' + url + '/tree/main/docs).',
    'To update a page, edit its source Markdown file in the repository.',
    '',
  ];
  const sections = new Set([...categories.keys(), ...groups.keys()]);
  for (const category of sections) {
    if (!groups.has(category)) continue;
    if (intro && (category === 'staff' || category === 'admin-tutorials')) continue;
    lines.push('## ' + (categories.get(category) ?? displayName(category)), '', ...groups.get(category), '');
  }
  lines.push('[Project README](' + url + '/blob/main/README.md)', '');
  if (intro) lines.push('</details>', '');
  return generated + lines.join('\n');
}

function renderPages(repository, staleness) {
  const results = new Map();
  const groups = new Map();
  let intro;
  for (const [source, page] of repository.pages) {
    const markdown = readFileSync(source, 'utf8');
    let rendered = rewriteLinks(markdown, source, repository);
    if (source === 'docs/admin-tutorials/README.md') {
      rendered = applyWarningAbovePlayer(rendered, staleness.get('tour-of-the-admin'));
      const boundary = rendered.indexOf('<!-- End of Wiki home introduction -->');
      if (boundary > 0) intro = rendered.slice(0, boundary).trim();
      rendered = annotateTutorialTables(rendered, staleness);
    }
    results.set(page + '.md', generated + rendered);

    const category = source.split('/')[2] ? source.split('/')[1] : 'General';
    const links = groups.get(category) ?? [];
    const link = '- [' + docTitle(source, markdown) + '](' + repository.url + '/wiki/' + page + ')';
    if (posix.dirname(source) === 'docs/' + category && /\/(index|readme)\.md$/i.test(source)) {
      links.unshift(link);
    } else {
      links.push(link);
    }
    groups.set(category, links);
  }
  results.set('Home.md', homePage(repository.url, groups, intro));
  return results;
}

function updateTutorialPages(wikiDirectory, existing, staleness) {
  for (const entry of existing) {
    if (!entry.isFile()) continue;
    const filePath = join(wikiDirectory, entry.name);
    const slug = entry.name.match(/^Admin-Tutorial--(.+)\.md$/)?.[1];
    if (entry.name !== 'Admin-Video-Tutorials.md' && !(slug && staleness.has(slug))) continue;
    const current = readFileSync(filePath, 'utf8');
    const updated = entry.name === 'Admin-Video-Tutorials.md'
      ? annotateTutorialTables(current, staleness)
      : applyWarningAbovePlayer(current, staleness.get(slug));
    if (updated !== current) writeFileSync(filePath, updated);
  }
}

function updateWiki(wikiDirectory, results, staleness) {
  const existing = readdirSync(wikiDirectory, { withFileTypes: true });
  const managed = new Set(existing.filter(entry => entry.isFile() && /^docs--.*\.md$/.test(entry.name))
    .filter(entry => readFileSync(join(wikiDirectory, entry.name), 'utf8').startsWith(generated))
    .map(entry => entry.name));
  for (const entry of existing) {
    if (!results.has(entry.name)) continue;
    if (!entry.isFile() || (entry.name !== 'Home.md' && !managed.has(entry.name))) {
      throw new Error('Wiki page conflicts with a generated page: ' + entry.name);
    }
  }
  for (const [filename, markdown] of results) {
    writeFileSync(join(wikiDirectory, filename), markdown);
  }
  for (const stale of managed) {
    if (!results.has(stale)) unlinkSync(join(wikiDirectory, stale));
  }
  updateTutorialPages(wikiDirectory, existing, staleness);
}

export function syncWiki(wikiDirectory, repositoryUrl, stalenessOptions = {}) {
  const repository = loadRepository(repositoryUrl);
  const staleness = collectTutorialStaleness(repositoryUrl, stalenessOptions);
  const results = renderPages(repository, staleness);
  if (repository.missing.size) {
    throw new Error('Broken repository links in docs/:\n' + [...repository.missing].join('\n'));
  }
  updateWiki(wikiDirectory, results, staleness);
  return repository.pages.size;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const [, , wikiDirectory, repositoryUrl] = process.argv;
  if (!wikiDirectory || !repositoryUrl) throw new Error('Usage: node sync.mjs <wiki checkout> <repository URL>');
  console.log('Prepared the Wiki home page and ' + syncWiki(wikiDirectory, repositoryUrl) + ' documentation pages.');
}
