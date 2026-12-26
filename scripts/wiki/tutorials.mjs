// One-time migration of the hand-written Admin tutorials. GitHub turns a standalone
// video attachment URL into a player. Release links and raw HTML do not do this.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const prefix = 'Admin-Tutorial--';
const index = 'Admin-Video-Tutorials';
const attachments = 'https://github.com/user-attachments/assets/';
const pilot = 'add-a-link-in-an-email';
const pilotId = 'ff7fab39-ffd5-4e68-8e9e-614c674af134';
const player = id => attachments + id + '\n\nEnglish narration and captions.';

function requireMatch(condition, message) {
  if (!condition) throw new Error(message);
}

export function catalog(readme, ids) {
  const videos = new Map();
  const used = new Set();
  for (const line of readme.split(/\r?\n/)) {
    const row = line.match(/\| (\d+:[0-5]\d) \| [\d.]+ MB \| .*?\(([a-z0-9-]+)\.mp4\) \|$/);
    if (!row) continue;
    const [, duration, slug] = row;
    const id = ids[slug];
    requireMatch(!videos.has(slug), 'Duplicate tutorial: ' + slug);
    requireMatch(typeof id === 'string' && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/.test(id),
      'Missing or malformed video attachment: ' + slug);
    requireMatch(!used.has(id), 'Duplicate attachment: ' + slug);
    used.add(id);
    videos.set(slug, { duration, id });
  }
  requireMatch(videos.size && videos.size === Object.keys(ids).length, 'Video list differs from the catalog');
  return videos;
}

function tutorial(text, slug, { duration, id }) {
  const start = text.indexOf('## Watch\n\n');
  const end = text.indexOf('\n\n_The videos use a demo copy', start);
  requireMatch(start > 0 && end > start && start === text.lastIndexOf('## Watch\n\n'),
    'Unexpected Watch section: ' + slug);
  const before = text.slice(0, start);
  const length = /\*\*Length:\*\* \d+:\d\d/;
  requireMatch(length.test(before), 'Missing length: ' + slug);
  const old = text.slice(start + '## Watch\n\n'.length, end);
  const parts = old.split('\n\n');
  const asset = '/releases/download/admin-tutorials/' + slug + '.mp4)';
  const legacy = parts.length === 3 && parts.every(line => !line.includes('\n')) &&
    parts[0].startsWith('[![') && parts[0].endsWith(asset) &&
    parts[1].includes('[Watch the video](') && parts[1].includes(asset) &&
    parts[2].startsWith('**In-repo copy (direct download):** [videos/' + slug + '.mp4]');
  requireMatch(legacy || old === player(id) || (slug === pilot && old === player(pilotId)),
    'Refusing to replace an unrecognized video or custom notes: ' + slug);
  return before.replace(length, '**Length:** ' + duration) + '## Watch\n\n' + player(id) + text.slice(end);
}

function tutorialIndex(text, videos) {
  const seen = new Set();
  const intro = 'Choose a tutorial below and press **Play** under **Watch**. You can pause the video ' +
    'and follow the numbered steps on the same page.';
  const updated = text.replace('Each page has the video link,', 'Each page has a video player,')
    .replace(/^GitHub cannot play videos inside a wiki page,[^\n]*\n\nThe video files are also stored in this wiki itself,[^\n]*$/m, intro)
    .replace(/(\(Admin-Tutorial--([a-z0-9-]+)\)[^\n]*?)\(\d+:\d\d\)$/gm, (_, lead, slug) => {
      const video = videos.get(slug);
      requireMatch(video, 'Unknown tutorial in the index: ' + slug);
      seen.add(slug);
      return lead + '(' + video.duration + ')';
    });
  requireMatch(updated.includes(intro) && seen.size === videos.size, 'Incomplete tutorial index or custom introduction');
  return updated;
}

export function migrate(directory, videos) {
  const pages = new Map();
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.endsWith('.md')) continue;
    const page = entry.name.slice(0, -3).replaceAll(' ', '-');
    if (page !== index && !page.startsWith(prefix)) continue;
    requireMatch(!pages.has(page), 'Ambiguous page name: ' + page);
    pages.set(page, join(directory, entry.name));
  }
  const changes = new Map();
  function plan(page, transform) {
    const path = pages.get(page);
    requireMatch(path, 'Missing page: ' + page);
    const source = readFileSync(path, 'utf8');
    const next = transform(source.replaceAll('\r\n', '\n'));
    const result = source.includes('\r\n') ? next.replaceAll('\n', '\r\n') : next;
    if (result !== source) changes.set(path, result);
  }
  for (const [slug, info] of videos) plan(prefix + slug, text => tutorial(text, slug, info));
  plan(index, text => tutorialIndex(text, videos));
  // Validate the whole set before touching any page.
  for (const [path, text] of changes) writeFileSync(path, text);
  return changes.size;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const directory = process.argv[2];
  const ids = JSON.parse(readFileSync(new URL('./tutorial-videos.json', import.meta.url), 'utf8'));
  const videos = catalog(readFileSync('docs/admin-tutorials/README.md', 'utf8'), ids);
  requireMatch(videos.size === 105 && directory, 'Expected 105 tutorials and a Wiki checkout');
  console.log('Validated ' + videos.size + ' videos. Updated ' + migrate(directory, videos) + ' Wiki pages.');
  requireMatch(migrate(directory, videos) === 0, 'Second pass would change the Wiki');
}
