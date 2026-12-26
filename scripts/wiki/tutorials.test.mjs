import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync, mkdirSync, symlinkSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { catalog, migrate } from './tutorials.mjs';

const ids = JSON.parse(readFileSync(new URL('./tutorial-videos.json', import.meta.url), 'utf8'));
const readme = readFileSync('docs/admin-tutorials/README.md', 'utf8');
const videos = catalog(readme, ids);
const player = 'https://github.com/user-attachments/assets/';
const pilot = 'add-a-link-in-an-email';
const index = 'Admin-Video-Tutorials.md';
const notes = '_The videos use a demo copy of the site._\n\n## Steps\n\n1. Keep these notes.\n\n## Warnings\n\nTest before sending.\n';
const filename = slug => 'Admin-Tutorial--' + slug + '.md';

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'wiki-players-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const put = (name, text) => writeFileSync(join(dir, name), text);
  const get = name => readFileSync(join(dir, name), 'utf8');
  const lines = [
    '# Admin video tutorials', '', 'Each page has the video link, a summary and tips.', '',
    'GitHub cannot play videos inside a wiki page, so each page shows a thumbnail.', '',
    'The video files are also stored in this wiki itself, in the videos folder.', '', '## Start here', '',
  ];
  let i = 0;
  for (const [slug] of videos) {
    const src = 'https://github.com/example/site/releases/download/admin-tutorials/' + slug;
    const old = slug === pilot ? player + 'ff7fab39-ffd5-4e68-8e9e-614c674af134\n\nEnglish narration and captions.' : [
      '[![Thumbnail](' + src + '-thumbnail.png)](' + src + '.mp4)',
      '▶ **[Watch the video](' + src + '.mp4)** (MP4, English narration and captions).',
      '**In-repo copy (direct download):** [videos/' + slug + '.mp4](videos/' + slug + '.mp4)',
    ].join('\n\n');
    put(filename(slug), '# Title\n\n**Section:** Test · **Length:** 0:01\n\n## Watch\n\n' + old + '\n\n' + notes);
    const link = '[Title](Admin-Tutorial--' + slug + ')';
    if (i++ < 6) lines.push('- **' + link + '** – Start here. (0:01)');
    lines.push('- ' + link + ' – Description. (0:01)');
  }
  put(index, lines.join('\n') + '\n');
  put('Home.md', 'Unrelated home page');
  put('Manual.md', 'Unrelated manual page');
  mkdirSync(join(dir, 'videos'));
  put('videos/example.mp4', 'Original');
  return { dir, get, put };
}

test('publishes one native player per tutorial, including the pilot, and refreshes repeated index links', t => {
  const { dir, get } = fixture(t);
  assert.equal(videos.size, 105);
  assert.equal(migrate(dir, videos), 106);
  assert.equal(migrate(dir, videos), 0);
  const contents = get(index);
  assert.equal(contents.match(/\(Admin-Tutorial--/g).length, 111);
  assert.doesNotMatch(contents, /0:01|GitHub cannot play|thumbnail/);
  for (const [slug, { duration, id }] of videos) {
    const page = get(filename(slug));
    assert.ok(page.includes('**Length:** ' + duration + '\n\n## Watch\n\n' + player + id + '\n\n'));
    assert.equal(page.split(player).length, 2);
    assert.ok(page.endsWith(notes));
    assert.doesNotMatch(page, /download|thumbnail/i);
    assert.ok(contents.includes('(Admin-Tutorial--' + slug + ') – Description. (' + duration + ')'));
  }
  assert.equal(get('Home.md'), 'Unrelated home page');
  assert.equal(get('Manual.md'), 'Unrelated manual page');
  assert.equal(get('videos/example.mp4'), 'Original');
});

test('rejects invalid, missing or reused attachments', () => {
  const broken = { ...ids };
  delete broken[pilot];
  assert.throws(() => catalog(readme, broken), /Missing/);
  broken[pilot] = 'https://example.com/';
  assert.throws(() => catalog(readme, broken), /malformed/);
  broken[pilot] = ids.inbox;
  assert.throws(() => catalog(readme, broken), /Duplicate/);
});

test('custom notes or a missing page stop publication without writing any other file', t => {
  const { dir, put, get } = fixture(t);
  const pilotText = get(filename(pilot));
  const target = filename('winners');
  put(target, get(target).replace('## Watch', '## Watch\n\nHandwritten note'));
  assert.throws(() => migrate(dir, videos), /custom notes/);
  assert.equal(get(filename(pilot)), pilotText);
  unlinkSync(join(dir, target));
  symlinkSync('Manual.md', join(dir, target));
  assert.throws(() => migrate(dir, videos), /Missing page/);
  assert.equal(get('Manual.md'), 'Unrelated manual page');
  assert.equal(get(filename(pilot)), pilotText);
});
