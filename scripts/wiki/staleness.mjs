import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { posix } from 'node:path';

const WARNING_START = '<!-- video-staleness-warning:start -->';
const WARNING_END = '<!-- video-staleness-warning:end -->';
const WARNING_RE = /<!-- video-staleness-warning:start -->[\s\S]*?<!-- video-staleness-warning:end -->[ \t]*\n*/g;
const PLAYER_RE = /^(https:\/\/github\.com\/user-attachments\/assets\/[^\s]+)$/m;

export function loadTutorialConfig(url = new URL('./tutorials.json', import.meta.url)) {
  return JSON.parse(readFileSync(url, 'utf8'));
}

function git(args, cwd) {
  return execFileSync('git', args, { cwd, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
}

function resolveCommit(ref, cwd) {
  try {
    return git(['rev-parse', '--verify', '-q', `${ref}^{commit}`], cwd).trim();
  } catch {
    return null;
  }
}

export function isAppSourceChange(path) {
  const match = path.match(/^src\/apps\/([^/]+)\/(.+)$/);
  if (!match) return null;
  const [, app, rest] = match;
  if (/\.md$/i.test(rest) || /(?:^|\/)(?:tests|__pycache__)(?:\/|$)/.test(rest) || rest === 'tests.py') return null;
  return app;
}

function parsePrCommit(sha, date, author, subject, body, repoUrl) {
  const lines = body.split(/\r?\n/).map(l => l.trim()).filter(l => l && !/^(?:Co-authored-by|Signed-off-by):/i.test(l));
  const merge = subject.match(/^Merge pull request #(\d+) from ([^/\s]+)\/([^\s]+)/);
  const squash = !merge && subject.match(/^(.*?)\s*\(#(\d+)\)$/);
  const number = merge?.[1] ?? squash?.[2] ?? null;
  const title = (merge ? lines[0] || subject : squash?.[1] || subject).replace(/\s+/g, ' ').trim();
  const isDependabot = (merge?.[3] ?? '').startsWith('dependabot/') ||
    /dependabot/i.test(author) || /^(?:chore|build)\(deps(?:-dev)?\):/i.test(title);
  return {
    sha, date, isDependabot,
    label: number ? `#${number}` : sha.slice(0, 7),
    title: title.replaceAll(/[<>]/g, ''),
    url: number ? `${repoUrl}/pull/${number}` : `${repoUrl}/commit/${sha}`,
  };
}

function readMp4Blobs(cwd) {
  const out = git(['ls-tree', '-r', '-z', 'HEAD', '--', 'docs/admin-tutorials'], cwd);
  const blobs = new Map();
  for (const entry of out.split('\0').filter(Boolean)) {
    const [meta, path] = entry.split('\t');
    if (/\.mp4$/i.test(path)) blobs.set(posix.basename(path, '.mp4'), { path, blob: meta.split(' ')[2] });
  }
  return blobs;
}

function findMp4ContentCommits(mp4Blobs, rankBySha, cwd) {
  const byBlob = new Map();
  for (const [slug, { blob }] of mp4Blobs) {
    if (!byBlob.has(blob)) byBlob.set(blob, []);
    byBlob.get(blob).push(slug);
  }
  const commitBySlug = new Map();
  const raw = git(['log', '--first-parent', '-m', '--raw', '--no-abbrev', '--format=COMMIT:%H', 'HEAD', '--', 'docs/admin-tutorials'], cwd);
  let currentSha = null;
  for (const line of raw.split('\n')) {
    if (line.startsWith('COMMIT:')) { currentSha = line.slice(7).trim(); continue; }
    if (!currentSha || !line.startsWith(':')) continue;
    const [, , oldBlob, newBlob] = line.split('\t')[0].split(' ');
    if (oldBlob === newBlob || !byBlob.has(newBlob) || !rankBySha.has(currentSha)) continue;
    for (const slug of byBlob.get(newBlob)) {
      if (!commitBySlug.has(slug)) commitBySlug.set(slug, currentSha);
    }
  }
  return commitBySlug;
}

function readPrCommitsSince(oldestSha, rankBySha, repoUrl, cwd) {
  const format = '%x1e%H%x1f%cd%x1f%an%x1f%s%x1f%b%x1d';
  const log = git(['log', '--first-parent', '-m', '--no-renames', '--name-only', '--date=short', `--format=${format}`, `${oldestSha}..HEAD`, '--', 'src/apps/'], cwd);
  const prs = [];
  for (const block of log.split('\x1e')) {
    if (!block.trim()) continue;
    const [headerPart, filesPart = ''] = block.split('\x1d');
    const [sha, date, author, subject, body = ''] = headerPart.split('\x1f');
    const rank = rankBySha.get(sha);
    if (rank === undefined) continue;
    const pr = parsePrCommit(sha, date, author, subject, body, repoUrl);
    if (pr.isDependabot) continue;
    const apps = new Set(filesPart.split('\n').map(l => isAppSourceChange(l.trim())).filter(Boolean));
    if (apps.size) prs.push({ ...pr, rank, apps });
  }
  return prs;
}

export function collectTutorialStaleness(repoUrl, { config = loadTutorialConfig(), maxRecent = 5, cwd = process.cwd() } = {}) {
  const result = new Map();
  if (!resolveCommit('HEAD', cwd)) return result;
  const mp4Blobs = readMp4Blobs(cwd);
  if (!mp4Blobs.size) return result;
  const chain = git(['log', '--first-parent', '--format=%H', 'HEAD'], cwd).split('\n').filter(Boolean);
  const rankBySha = new Map(chain.map((sha, index) => [sha, index]));
  const mp4Commits = findMp4ContentCommits(mp4Blobs, rankBySha, cwd);

  const baselineRanks = new Map();
  let oldestRank = -1;
  for (const [slug, entry] of Object.entries(config.tutorials ?? {})) {
    if (!mp4Blobs.has(slug)) continue;
    let overrideSha = null;
    if (entry.baseline) {
      overrideSha = resolveCommit(entry.baseline, cwd);
      if (!overrideSha) throw new Error(`Invalid tutorial baseline commit for ${slug}: ${entry.baseline}`);
    }
    const ranks = [mp4Commits.get(slug), overrideSha].filter(Boolean)
      .map(sha => rankBySha.get(sha)).filter(rank => rank !== undefined);
    if (!ranks.length) continue;
    const rank = Math.min(...ranks);
    baselineRanks.set(slug, rank);
    if (rank > oldestRank) oldestRank = rank;
  }
  const prs = oldestRank > 0 ? readPrCommitsSince(chain[oldestRank], rankBySha, repoUrl, cwd) : [];
  for (const [slug, baselineRank] of baselineRanks) {
    const apps = config.tutorials[slug].apps;
    const matching = prs.filter(pr => pr.rank < baselineRank && apps.some(app => pr.apps.has(app)));
    result.set(slug, { apps, totalBehind: matching.length, recentPrs: matching.slice(0, maxRecent) });
  }
  return result;
}

export function formatWarningBlock(status) {
  if (!status?.totalBehind) return '';
  const { totalBehind, recentPrs, apps } = status;
  const noun = totalBehind === 1 ? 'pull request' : 'pull requests';
  const verb = totalBehind === 1 ? 'has' : 'have';
  const modLabel = apps.length === 1 ? `module (\`${apps[0]}\`)` : `modules (${apps.map(a => `\`${a}\``).join(', ')})`;
  const heading = totalBehind > recentPrs.length ? `Most recent ${recentPrs.length} changes (of ${totalBehind}):` : 'Recent changes:';
  return [
    WARNING_START,
    '> [!WARNING]',
    `> **This video may be out of date** — **${totalBehind} ${noun}** affecting the underlying ${modLabel} ${verb} been merged since this tutorial was recorded.`,
    '>',
    `> ${heading}`,
    ...recentPrs.map(pr => `> - [${pr.label}](${pr.url}) — ${pr.title} (${pr.date})`),
    WARNING_END,
  ].join('\n');
}

export function applyWarningAbovePlayer(markdown, status) {
  const clean = markdown.replace(WARNING_RE, '');
  const warning = formatWarningBlock(status);
  if (!warning) return clean;
  if (PLAYER_RE.test(clean)) return clean.replace(PLAYER_RE, `${warning}\n\n$1`);
  return clean.replace(/^(## Watch\n\n)/m, `$1${warning}\n\n`);
}

function splitTableRow(line) {
  const trimmed = line.trim();
  if (!trimmed.startsWith('|') || !trimmed.endsWith('|')) return null;
  return trimmed.slice(1, -1).split(/(?<!\\)\|/).map(cell => cell.trim());
}

export function annotateTutorialTables(markdown, stalenessBySlug) {
  if (!stalenessBySlug?.size) return markdown;
  const lines = markdown.split('\n');
  for (let start = 0; start < lines.length; start++) {
    if (!lines[start].trim().startsWith('|')) continue;
    let end = start;
    while (end < lines.length && lines[end].trim().startsWith('|')) end++;
    const rows = lines.slice(start, end).map(splitTableRow);
    if (rows.length >= 3 && !rows.some(r => r === null) && rows.slice(2).some(r => /Admin-Tutorial--[a-z0-9-]+/i.test(r[0]))) {
      const hasStatus = rows[0][2]?.toLowerCase() === 'status';
      if (!hasStatus) { rows[0].splice(2, 0, 'Status'); rows[1].splice(2, 0, '---'); }
      for (let i = 2; i < rows.length; i++) {
        const slug = rows[i][0].match(/Admin-Tutorial--([a-z0-9-]+)/i)?.[1];
        const status = slug && stalenessBySlug.get(slug);
        const badge = status ? (status.totalBehind ? `⚠️ ${status.totalBehind} PR${status.totalBehind === 1 ? '' : 's'} behind` : 'Up to date') : (hasStatus ? rows[i][2] : '—');
        if (hasStatus) rows[i][2] = badge;
        else rows[i].splice(2, 0, badge);
      }
      lines.splice(start, end - start, ...rows.map(r => '| ' + r.join(' | ') + ' |'));
    }
    start = end - 1;
  }
  return lines.join('\n');
}
