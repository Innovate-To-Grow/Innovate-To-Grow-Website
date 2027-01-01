import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  annotateTutorialTables,
  applyWarningAbovePlayer,
  collectTutorialStaleness,
  isRelevantSourceFile,
  loadTutorialConfig,
  matchesTutorial,
  parseIgnoredPrs,
} from './staleness.mjs';

const repoRoot = fileURLToPath(new URL('../../', import.meta.url));
const url = 'https://github.com/example/project';

test('tutorials.json maps every tracked admin tutorial MP4 to valid Django apps and live paths', () => {
  const { tutorials } = loadTutorialConfig();
  const apps = new Set(readdirSync(join(repoRoot, 'src/apps'), { withFileTypes: true })
    .filter(e => e.isDirectory() && e.name !== '__pycache__').map(e => e.name));
  const trackedSrc = execFileSync('git', ['ls-files', 'src/'], { cwd: repoRoot, encoding: 'utf8' }).split('\n').filter(Boolean);
  const mp4s = execFileSync('git', ['ls-files', 'docs/admin-tutorials'], { cwd: repoRoot, encoding: 'utf8' })
    .split('\n').filter(path => /\.mp4$/i.test(path));
  assert.deepEqual(Object.keys(tutorials).sort(), mp4s.map(p => p.split('/').pop().replace(/\.mp4$/i, '')).sort());
  for (const [slug, entry] of Object.entries(tutorials)) {
    assert.ok(Array.isArray(entry.apps) && entry.apps.length > 0, `Missing apps for ${slug}`);
    assert.ok(Array.isArray(entry.paths) && entry.paths.length > 0, `Missing paths for ${slug}`);
    for (const app of entry.apps) assert.ok(apps.has(app), `Unknown Django app ${app} for ${slug}`);
    for (const prefix of entry.paths) assert.ok(trackedSrc.some(f => f.startsWith(prefix)), `Dead path prefix ${prefix} for ${slug}`);
  }
});

test('path and ignore filters exclude tests, docs, migrations and ignored PR markers', () => {
  assert.equal(isRelevantSourceFile('src/apps/core/admin/service_credentials/aws_smtp/test_send_mixin.py'), true);
  assert.equal(isRelevantSourceFile('src/apps/core/templates/admin/core/test_send/form.html'), true);
  assert.equal(isRelevantSourceFile('src/config/settings/base/integrations/admin/layout/navigation.py'), true);
  assert.equal(isRelevantSourceFile('src/apps/cms/tests/test_pages.py'), false);
  assert.equal(isRelevantSourceFile('src/apps/cms/migrations/0001_initial.py'), false);
  assert.equal(isRelevantSourceFile('src/apps/cms/migrations/data/README.md'), false);
  assert.equal(matchesTutorial(['src/apps/cms/api/views.py'], { apps: ['cms'], paths: ['src/apps/cms/admin/cms/'] }), false);
  assert.equal(matchesTutorial(['src/apps/cms/admin/cms/sponsors/views.py'], { apps: ['cms'], paths: ['src/apps/cms/admin/cms/sponsors/'] }), true);
  assert.deepEqual([...parseIgnoredPrs('1059, #1060', [1053])].sort(), ['1053', '1059', '1060']);
  assert.deepEqual([...parseIgnoredPrs('[1071, 1072]')].sort(), ['1071', '1072']);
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
    git('checkout', '-qb', branch);
    for (const [path, content] of files) {
      mkdirSync(dirname(join(root, path)), { recursive: true });
      writeFileSync(join(root, path), content);
      git('add', path);
    }
    git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'commit', '-q', '--author', author, '-m', 'PR work');
    git('checkout', '-q', 'main');
    git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'merge', '--no-ff', '-q', branch, '-m', message);
    return git('rev-parse', 'HEAD');
  };
  git('init', '-q', '-b', 'main');
  commitFile('README.md', '# Repo\n', 'Initial commit');
  return { root, git, commitFile, mergeBranch };
}

test('tracks path-scoped PR staleness across renames and ignores noise/labeled PRs', t => {
  const { root, git, commitFile, mergeBranch } = setupSyntheticRepo(t);
  commitFile('docs/admin-tutorials/tour-of-the-admin.mp4', 'video-tour-v1', 'Add tour');
  commitFile('docs/admin-tutorials/add-a-member.mp4', 'video-member-v1', 'Add member');
  mkdirSync(join(root, 'docs/admin-tutorials/01-getting-started'), { recursive: true });
  mkdirSync(join(root, 'docs/admin-tutorials/02-members'), { recursive: true });
  git('mv', 'docs/admin-tutorials/tour-of-the-admin.mp4', 'docs/admin-tutorials/01-getting-started/tour-of-the-admin.mp4');
  git('mv', 'docs/admin-tutorials/add-a-member.mp4', 'docs/admin-tutorials/02-members/add-a-member.mp4');
  git('-c', 'user.name=Dev', '-c', 'user.email=dev@example.com', 'commit', '-q', '-m', 'Organize videos');

  // Noise PRs: tests, docs, Dependabot, non-matching app subpaths, [wiki:no-video-impact], WIKI_IGNORED_PRS.
  mergeBranch('pr-tests', [['src/apps/authn/tests/test_member.py', 'pass\n']], 'Merge pull request #101 from org/t\n\nTests');
  mergeBranch('pr-docs', [['src/apps/core/README.md', 'docs\n']], 'Merge pull request #102 from org/d\n\nDocs');
  mergeBranch('dependabot/pip/src/dj', [['src/apps/authn/admin/members/member/admin.py', 'dep\n']],
    'Merge pull request #103 from org/dependabot/pip/src/dj\n\nchore(deps): bump', 'dependabot[bot] <bot@example.com>');
  mergeBranch('pr-api', [['src/apps/authn/serializers/auth/login.py', 'api\n']], 'Merge pull request #104 from org/api\n\nAPI only');
  mergeBranch('pr-skip-marker', [['src/apps/authn/admin/members/member/admin.py', 'm\n']],
    'Merge pull request #105 from org/refactor\n\nRefactor\n\n[wiki:no-video-impact]');
  mergeBranch('pr-skip-label', [['src/apps/authn/admin/members/member/admin.py', 'l\n']],
    'Merge pull request #106 from org/label\n\nLabeled no impact');

  for (let i = 1; i <= 7; i++) {
    mergeBranch(`pr-authn-${i}`, [['src/apps/authn/admin/members/member/admin.py', `v${i}\n`]],
      `Merge pull request #${200 + i} from org/feat-${i}\n\nAuthn admin ${i}`);
  }
  const corePr = mergeBranch('pr-core', [['src/config/settings/base/integrations/admin/layout/navigation.py', 'nav\n']],
    'Merge pull request #300 from org/core-ui\n\nSidebar update');

  const config = {
    tutorials: {
      'tour-of-the-admin': { apps: ['core'], paths: ['src/config/settings/base/integrations/admin/layout/'] },
      'add-a-member': { apps: ['authn'], paths: ['src/apps/authn/admin/members/member/'], ignorePrs: [201] },
    },
  };
  const staleness = collectTutorialStaleness(url, { config, maxRecent: 5, ignoredPrs: '106', cwd: root });
  assert.equal(staleness.get('tour-of-the-admin').totalBehind, 1);
  assert.equal(staleness.get('add-a-member').totalBehind, 6);
  assert.equal(staleness.get('add-a-member').recentPrs.length, 5);
  assert.equal(staleness.get('add-a-member').recentPrs[0].label, '#207');

  const page = '# Add a member\n\n## Watch\n\nhttps://github.com/user-attachments/assets/abc-123\n\n## Steps\n';
  const warned = applyWarningAbovePlayer(page, staleness.get('add-a-member'));
  assert.match(warned, /> \[!WARNING\]/);
  assert.match(warned, /\*\*6 pull requests\*\*/);
  assert.equal(applyWarningAbovePlayer(warned, staleness.get('add-a-member')), warned);
  assert.equal(applyWarningAbovePlayer(warned, { apps: ['authn'], totalBehind: 0, recentPrs: [] }), page);

  const indexMd = '| Video | Time | What you’ll learn |\n| --- | ---: | --- |\n| [Tour](Admin-Tutorial--tour-of-the-admin) | 2:38 | Overview |\n| [Add](Admin-Tutorial--add-a-member) | 1:52 | Create member |\n';
  const annotated = annotateTutorialTables(indexMd, staleness);
  assert.match(annotated, /\| ⚠️ 1 PR \|/);
  assert.match(annotated, /\| ⚠️ 6 PRs \|/);
  assert.equal(annotateTutorialTables(annotated, staleness), annotated);

  const overridden = collectTutorialStaleness(url, {
    config: { tutorials: { 'tour-of-the-admin': { apps: ['core'], paths: ['src/config/settings/base/integrations/admin/layout/'], baseline: corePr } } },
    cwd: root,
  });
  assert.equal(overridden.get('tour-of-the-admin').totalBehind, 0);
});

test('syncWiki creates review queue, summary banners, warnings, and clears on re-record', t => {
  const { root, commitFile, mergeBranch } = setupSyntheticRepo(t);
  const wiki = join(root, 'wiki');
  mkdirSync(wiki);
  commitFile('docs/admin-tutorials/02-members/add-a-member.mp4', 'v1', 'Add video');
  commitFile('docs/admin-tutorials/01-getting-started/tour-of-the-admin.mp4', 'tour-v1', 'Add tour');
  commitFile('docs/admin-tutorials/README.md', [
    '# Admin video tutorials', '', 'https://github.com/user-attachments/assets/tour-1', '',
    '<!-- End of Wiki home introduction -->', '', '## The tutorials', '',
    '| Watch with steps | Length | MP4 |', '| --- | ---: | ---: |',
    `| [Add a member](${url}/wiki/Admin-Tutorial--add-a-member) | 1:52 | [1 MB](02-members/add-a-member.mp4) |`,
  ].join('\n'), 'Add README');
  commitFile('docs/staff/README.md', '# Staff', 'Add staff');
  mergeBranch('pr-authn', [['src/apps/authn/admin/members/member/admin.py', 'x\n']],
    'Merge pull request #501 from org/authn-fix\n\nFix member view');
  mergeBranch('pr-core', [['src/config/settings/base/integrations/admin/layout/navigation.py', 'y\n']],
    'Merge pull request #502 from org/core-fix\n\nUpdate admin shell');

  writeFileSync(join(wiki, 'Admin-Video-Tutorials.md'), [
    '# Admin video tutorials', '', '## Start here', '',
    '| Video | Time | What you’ll learn |', '| --- | ---: | --- |',
    '| [Add a member](Admin-Tutorial--add-a-member) | 1:52 | Create a member |',
  ].join('\n'));
  writeFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'),
    '# Add a member\n\n## Watch\n\nhttps://github.com/user-attachments/assets/mem-1\n');

  execFileSync(process.execPath, [fileURLToPath(new URL('./sync.mjs', import.meta.url)), wiki, url], { cwd: root });
  assert.match(readFileSync(join(wiki, 'Home.md'), 'utf8'), /> \[!WARNING\][\s\S]*#502[\s\S]*Outdated-Admin-Videos/);
  assert.match(readFileSync(join(wiki, 'docs--admin-tutorials--readme.md'), 'utf8'), /Outdated videos review queue[\s\S]*\| ⚠️ 1 PR \|/);
  assert.match(readFileSync(join(wiki, 'Admin-Video-Tutorials.md'), 'utf8'), /Outdated videos review queue[\s\S]*\| ⚠️ 1 PR \|/);
  assert.match(readFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'), 'utf8'), /#501[\s\S]*assets\/mem-1/);
  assert.match(readFileSync(join(wiki, 'Outdated-Admin-Videos.md'), 'utf8'), /# Admin video review queue[\s\S]*Add a member[\s\S]*#501/);

  commitFile('docs/admin-tutorials/02-members/add-a-member.mp4', 'v2-rerecorded', 'Re-record add-a-member');
  execFileSync(process.execPath, [fileURLToPath(new URL('./sync.mjs', import.meta.url)), wiki, url], { cwd: root });
  assert.doesNotMatch(readFileSync(join(wiki, 'Admin-Tutorial--add-a-member.md'), 'utf8'), /\[!WARNING\]/);
  assert.match(readFileSync(join(wiki, 'Admin-Video-Tutorials.md'), 'utf8'), /\| Up to date \|/);
});
