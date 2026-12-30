import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  annotateTutorialTables,
  applyWarningAbovePlayer,
  collectTutorialStaleness,
  isAppSourceChange,
  loadTutorialConfig,
} from './staleness.mjs';

const repoRoot = fileURLToPath(new URL('../../', import.meta.url));
const url = 'https://github.com/example/project';

test('tutorials.json maps every tracked admin tutorial MP4 to valid Django apps', () => {
  const { tutorials } = loadTutorialConfig();
  const apps = new Set(readdirSync(join(repoRoot, 'src/apps'), { withFileTypes: true })
    .filter(entry => entry.isDirectory() && entry.name !== '__pycache__').map(entry => entry.name));
  const mp4s = execFileSync('git', ['ls-files', 'docs/admin-tutorials'], { cwd: repoRoot, encoding: 'utf8' })
    .split('\n').filter(path => /\.mp4$/i.test(path));
  const slugsFromRepo = mp4s.map(path => path.split('/').pop().replace(/\.mp4$/i, '')).sort();
  assert.deepEqual(Object.keys(tutorials).sort(), slugsFromRepo);
  for (const [slug, entry] of Object.entries(tutorials)) {
    assert.ok(Array.isArray(entry.apps) && entry.apps.length > 0, `Missing apps for ${slug}`);
    for (const app of entry.apps) assert.ok(apps.has(app), `Unknown Django app ${app} for ${slug}`);
  }
});

test('isAppSourceChange excludes tests, markdown and pycache while keeping production modules', () => {
  assert.equal(isAppSourceChange('src/apps/cms/models/page.py'), 'cms');
  assert.equal(isAppSourceChange('src/apps/core/admin/service_credentials/aws_smtp/test_send_mixin.py'), 'core');
  assert.equal(isAppSourceChange('src/apps/core/templates/admin/core/test_send/form.html'), 'core');
  assert.equal(isAppSourceChange('src/apps/cms/tests/test_pages.py'), null);
  assert.equal(isAppSourceChange('src/apps/cms/tests.py'), null);
  assert.equal(isAppSourceChange('src/apps/cms/migrations/data/README.md'), null);
  assert.equal(isAppSourceChange('pages/src/App.tsx'), null);
});

function setupSyntheticRepo(t) {
  const root = mkdtempSync(join(tmpdir(), 'wiki-staleness-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim();
  const commitFile = (path, content, message, author = 'Dev <dev@example.com>') => {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), content);
    git('add', path);
    git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'commit', '-q', '--author', author, '-m', message);
    return git('rev-parse', 'HEAD');
  };
  const mergeBranch = (branch, files, message, author = 'Dev <dev@example.com>') => {
    const base = git('rev-parse', 'HEAD');
    git('checkout', '-qb', branch);
    for (const [path, content] of files) {
      mkdirSync(dirname(join(root, path)), { recursive: true });
      writeFileSync(join(root, path), content);
      git('add', path);
    }
    git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'commit', '-q', '--author', author, '-m', 'PR work');
    git('checkout', '-q', 'main');
    git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'merge', '--no-ff', '-q', branch, '-m', message);
    assert.notEqual(git('rev-parse', 'HEAD'), base);
    return git('rev-parse', 'HEAD');
  };
  git('init', '-q', '-b', 'main');
  commitFile('README.md', '# Repo\n', 'Initial commit');
  return { root, git, commitFile, mergeBranch };
}

test('detects PR staleness across renames, ignores tests/docs/dependabot, and supports baseline overrides', t => {
  const { root, git, commitFile, mergeBranch } = setupSyntheticRepo(t);
  const wiki = join(root, 'wiki');
  mkdirSync(wiki);
  commitFile('docs/admin-tutorials/tour-of-the-admin.mp4', 'video-tour-v1', 'Add tour video');
  commitFile('docs/admin-tutorials/add-a-member.mp4', 'video-member-v1', 'Add member video');
  commitFile('docs/admin-tutorials/README.md', [
    '# Admin video tutorials', '', 'https://github.com/user-attachments/assets/tour-1', '',
    '<!-- End of Wiki home introduction -->', '',
    '| Watch with steps | Length | MP4 |', '| --- | ---: | ---: |',
    `| [Tour](${url}/wiki/Admin-Tutorial--tour-of-the-admin) | 2:38 | [1 MB](01-getting-started/tour-of-the-admin.mp4) |`,
    `| [Add a member](${url}/wiki/Admin-Tutorial--add-a-member) | 1:52 | [1 MB](02-members/add-a-member.mp4) |`,
  ].join('\n'), 'Add README');

  // Pure rename of MP4 into topic folders must NOT reset baseline.
  mkdirSync(join(root, 'docs/admin-tutorials/01-getting-started'), { recursive: true });
  mkdirSync(join(root, 'docs/admin-tutorials/02-members'), { recursive: true });
  git('mv', 'docs/admin-tutorials/tour-of-the-admin.mp4', 'docs/admin-tutorials/01-getting-started/tour-of-the-admin.mp4');
  git('mv', 'docs/admin-tutorials/add-a-member.mp4', 'docs/admin-tutorials/02-members/add-a-member.mp4');
  git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'commit', '-q', '-m', 'Organize videos');

  // Noise PRs: tests-only, docs-only, Dependabot.
  mergeBranch('pr-tests', [['src/apps/authn/tests/test_member.py', 'pass\n']],
    'Merge pull request #101 from org/test-only\n\nTests only');
  mergeBranch('pr-docs', [['src/apps/core/README.md', 'docs\n']],
    'Merge pull request #102 from org/docs-only\n\nDocs only');
  mergeBranch('dependabot/pip/src/django', [['src/apps/authn/models.py', 'dep\n']],
    'Merge pull request #103 from org/dependabot/pip/src/django\n\nchore(deps): bump django', 'dependabot[bot] <bot@example.com>');

  // Real PRs touching authn and core (7 PRs for authn, 1 for core).
  for (let i = 1; i <= 7; i++) {
    mergeBranch(`pr-authn-${i}`, [['src/apps/authn/views.py', `v${i}\n`]],
      `Merge pull request #${200 + i} from org/feat-${i}\n\nAuthn change ${i}`);
  }
  const corePr = mergeBranch('pr-core', [['src/apps/core/admin.py', 'core\n']],
    'Merge pull request #300 from org/core-ui\n\nCore sidebar change');

  const config = {
    tutorials: {
      'tour-of-the-admin': { apps: ['core'] },
      'add-a-member': { apps: ['authn'] },
    },
  };
  const staleness = collectTutorialStaleness(url, { config, maxRecent: 5, cwd: root });
  assert.equal(staleness.get('tour-of-the-admin').totalBehind, 1);
  assert.equal(staleness.get('add-a-member').totalBehind, 7);
  assert.equal(staleness.get('add-a-member').recentPrs.length, 5);
  assert.equal(staleness.get('add-a-member').recentPrs[0].label, '#207');

  const page = '# Add a member\n\n## Watch\n\nhttps://github.com/user-attachments/assets/abc-123\n\n## Steps\n';
  const warned = applyWarningAbovePlayer(page, staleness.get('add-a-member'));
  assert.match(warned, /> \[!WARNING\]/);
  assert.match(warned, /\*\*7 pull requests\*\*/);
  assert.match(warned, /Most recent 5 changes \(of 7\):/);
  assert.ok(warned.indexOf('> [!WARNING]') < warned.indexOf('https://github.com/user-attachments/assets/abc-123'));
  assert.equal(applyWarningAbovePlayer(warned, staleness.get('add-a-member')), warned);
  assert.equal(applyWarningAbovePlayer(warned, { apps: ['authn'], totalBehind: 0, recentPrs: [] }), page);

  const indexMd = [
    '| Video | Time | What you’ll learn |', '| --- | ---: | --- |',
    '| [Tour](Admin-Tutorial--tour-of-the-admin) | 2:38 | Overview |',
    '| [Add](Admin-Tutorial--add-a-member) | 1:52 | Create member |',
  ].join('\n');
  const annotated = annotateTutorialTables(indexMd, staleness);
  assert.match(annotated, /\| Video \| Time \| Status \| What you’ll learn \|/);
  assert.match(annotated, /\| ⚠️ 1 PR behind \|/);
  assert.match(annotated, /\| ⚠️ 7 PRs behind \|/);
  assert.equal(annotateTutorialTables(annotated, staleness), annotated);

  // Explicit baseline override resets staleness.
  const overridden = collectTutorialStaleness(url, {
    config: { tutorials: { 'tour-of-the-admin': { apps: ['core'], baseline: corePr } } },
    cwd: root,
  });
  assert.equal(overridden.get('tour-of-the-admin').totalBehind, 0);
  assert.ok(existsSync(join(repoRoot, 'scripts/wiki/tutorials.json')));
});

test('syncWiki updates Home.md, docs--admin-tutorials--readme.md, Admin-Video-Tutorials.md and Admin-Tutorial--*.md', t => {
  const { root, git, commitFile, mergeBranch } = setupSyntheticRepo(t);
  const wiki = join(root, 'wiki');
  mkdirSync(wiki);
  commitFile('docs/admin-tutorials/02-members/add-a-member.mp4', 'v1', 'Add video');
  commitFile('docs/admin-tutorials/01-getting-started/tour-of-the-admin.mp4', 'tour-v1', 'Add tour');
  commitFile('docs/admin-tutorials/README.md', [
    '# Admin video tutorials', '', 'https://github.com/user-attachments/assets/tour-1', '',
    '<!-- End of Wiki home introduction -->', '',
    '| Watch with steps | Length | MP4 |', '| --- | ---: | ---: |',
    `| [Add a member](${url}/wiki/Admin-Tutorial--add-a-member) | 1:52 | [1 MB](02-members/add-a-member.mp4) |`,
  ].join('\n'), 'Add README');
  commitFile('docs/staff/README.md', '# Staff', 'Add staff');
  mergeBranch('pr-authn', [['src/apps/authn/views.py', 'x\n']],
    'Merge pull request #501 from org/authn-fix\n\nFix member view');
  mergeBranch('pr-core', [['src/apps/core/admin.py', 'y\n']],
    'Merge pull request #502 from org/core-fix\n\nUpdate admin shell');

  writeFileSync(join(wiki, 'Admin-Video-Tutorials.md'), [
    '| Video | Time | What you’ll learn |', '| --- | ---: | --- |',
    '| [Add a member](Admin-Tutorial--add-a-member) | 1:52 | Create a member |',
  ].join('\n'));
  writeFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'),
    '# Add a member\n\n## Watch\n\nhttps://github.com/user-attachments/assets/mem-1\n');

  execFileSync(process.execPath, [
    fileURLToPath(new URL('./sync.mjs', import.meta.url)), wiki, url,
  ], { cwd: root });

  assert.match(readFileSync(join(wiki, 'Home.md'), 'utf8'), /> \[!WARNING\][\s\S]*#502/);
  assert.match(readFileSync(join(wiki, 'docs--admin-tutorials--readme.md'), 'utf8'), /\| ⚠️ 1 PR behind \|/);
  assert.match(readFileSync(join(wiki, 'Admin-Video-Tutorials.md'), 'utf8'), /\| ⚠️ 1 PR behind \|/);
  assert.match(readFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'), 'utf8'), /#501[\s\S]*assets\/mem-1/);

  // Re-recording the MP4 clears the warning and resets table status to Up to date.
  commitFile('docs/admin-tutorials/02-members/add-a-member.mp4', 'v2-rerecorded', 'Re-record add-a-member');
  git('status', '--short');
  execFileSync(process.execPath, [
    fileURLToPath(new URL('./sync.mjs', import.meta.url)), wiki, url,
  ], { cwd: root });
  assert.doesNotMatch(readFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'), 'utf8'), /\[!WARNING\]/);
  assert.match(readFileSync(join(wiki, 'Admin-Video-Tutorials.md'), 'utf8'), /\| Up to date \|/);
});
