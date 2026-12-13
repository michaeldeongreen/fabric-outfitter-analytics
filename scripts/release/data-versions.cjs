const { execFileSync } = require('node:child_process');
const { appendFileSync, readFileSync } = require('node:fs');

const shaPattern = /^[0-9a-f]{40}$/;
const tagPattern = /^data-v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
const main = 'refs/remotes/origin/main';
const workflow = '.github/workflows/release-versions.yml';
const command = (program, ...args) =>
  execFileSync(program, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'inherit'] }).trim();
const git = (...args) => command('git', ...args);
const lines = (text) => text ? text.split(/\r?\n/) : [];

function classify(changed, labels) {
  const increments = labels.filter((label) => ['major', 'minor', 'patch'].includes(label));
  if (increments.length !== Number(changed)) {
    throw new Error(changed ? 'Fabric definition changes require exactly one major, minor or patch label.'
      : 'Remove the version label: no Fabric definitions changed.');
  }
  return increments[0];
}

function nextTag(previous, increment) {
  if (!previous) return 'data-v0.1.0';
  const [major, minor, patch] = previous.match(tagPattern).slice(1).map(BigInt);
  if (increment === 'major') return `data-v${major + 1n}.0.0`;
  if (increment === 'minor') return `data-v${major}.${minor + 1n}.0`;
  return `data-v${major}.${minor}.${patch + 1n}`;
}

function labelsAtMerge(timeline, sha) {
  const labels = new Set();
  for (const event of timeline) {
    if (event.event === 'labeled') labels.add(event.label.name);
    if (event.event === 'unlabeled') labels.delete(event.label.name);
    if (event.event === 'merged' && event.commit_id === sha) return [...labels];
  }
  throw new Error(`Missing PR merge evidence for ${sha}.`);
}

function requireSha(sha) {
  if (!shaPattern.test(sha ?? '')) throw new Error('Expected a full lowercase commit SHA.');
}

function changed(base, head) {
  requireSha(base);
  requireSha(head);
  return Boolean(git('diff', '--name-only', base, head, '--', 'data/fabric'));
}

function api(path) {
  return JSON.parse(command('gh', 'api', `repos/${process.env.GITHUB_REPOSITORY}/${path}`));
}

function pages(path) {
  return JSON.parse(command('gh', 'api', '--paginate', '--slurp',
    `repos/${process.env.GITHUB_REPOSITORY}/${path}?per_page=100`)).flat();
}

function verifyRelease() {
  const { GITHUB_EVENT_NAME: event, GITHUB_REF: ref, GITHUB_SHA: eventSha,
    RELEASE_TAG: tag, EXPECTED_SHA: sha, GITHUB_OUTPUT: output } = process.env;
  requireSha(sha);
  if (!tagPattern.test(tag ?? '')) throw new Error('Expected data-vX.Y.Z.');
  if ((event !== 'workflow_dispatch' || ref !== 'refs/heads/main') &&
      (event !== 'push' || ref !== `refs/tags/${tag}` || eventSha !== sha)) {
    throw new Error('Use main for manual runs or a matching data tag push.');
  }
  const tagRef = `refs/tags/${tag}`;
  const remote = api(`git/ref/tags/${tag}`).object;
  if (remote.type !== 'commit' || remote.sha !== sha || git('rev-parse', '--verify', tagRef) !== sha) {
    throw new Error('The local and remote lightweight tag must point to the supplied SHA.');
  }
  git('merge-base', '--is-ancestor', sha, main);
  appendFileSync(output, `source_sha=${sha}\n`);
  console.log(`Verified ${tag} at ${sha}.`);
}

function publish() {
  const { GITHUB_REF: ref, GITHUB_SHA: target } = process.env;
  if (ref !== 'refs/heads/main') throw new Error('Publish from main only.');
  requireSha(target);
  git('fetch', '--tags', 'origin', `refs/heads/main:${main}`);
  const history = lines(git('rev-list', '--first-parent', '--reverse', main));
  const activations = lines(git('log', '--first-parent', '--full-history', '--diff-merges=first-parent',
    '--diff-filter=ADT', '--format=%H', '--no-patch', main, '--', workflow));
  const start = history.indexOf(activations[0]);
  const end = history.indexOf(target);
  if (activations.length !== 1 || start < 1 || end < start || changed(history[start - 1], history[start])) {
    throw new Error('Expected one workflow bootstrap on main without Fabric definition changes.');
  }

  const tags = new Map();
  for (const tag of lines(git('tag', '--list', 'data-v*', '--sort=version:refname'))) {
    if (!tagPattern.test(tag)) continue;
    const oid = git('rev-parse', `refs/tags/${tag}`);
    const position = history.indexOf(oid);
    if (position < 0 || tags.has(position)) throw new Error(`Unexpected release history at ${tag}.`);
    tags.set(position, tag);
  }

  let latest = [...tags].filter(([position]) => position < start).at(-1)?.[1];
  const pending = [];
  for (let index = start; index <= end; index++) {
    const sha = history[index];
    const existing = tags.get(index);
    if (!changed(history[index - 1], sha)) {
      if (existing) throw new Error(`${existing} tags a commit without Fabric definition changes.`);
      continue;
    }
    const prs = pages(`commits/${sha}/pulls`).filter((pr) =>
      pr.merged_at && pr.merge_commit_sha === sha && pr.base.ref === 'main');
    if (prs.length !== 1) throw new Error(`Expected one merged PR for ${sha}.`);
    const increment = classify(true, labelsAtMerge(pages(`issues/${prs[0].number}/timeline`), sha));
    const expected = nextTag(latest, increment);
    if (existing !== expected && (existing || [...tags.keys()].some((position) => position > index))) {
      throw new Error(`Unexpected or missing tag at ${sha}; expected ${expected}.`);
    }
    if (!existing) pending.push([sha, expected]);
    latest = expected;
  }
  for (const [sha, tag] of pending) {
    const tagRef = `refs/tags/${tag}`;
    git('push', 'origin', `${sha}:${tagRef}`);
    if (git('ls-remote', '--refs', 'origin', tagRef) !== `${sha}\t${tagRef}`) {
      throw new Error(`Could not verify the published tag ${tag}.`);
    }
    console.log(`Published ${tag} at ${sha}.`);
  }
  if (!pending.length) console.log('No new data versions to publish.');
}

if (require.main === module) {
  try {
    switch (process.argv[2]) {
      case 'classify': {
        const event = JSON.parse(readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8'));
        const label = classify(changed(process.env.BASE, process.env.GITHUB_SHA),
          event.pull_request.labels.map(({ name }) => name));
        console.log(label ? `Data version increment: ${label}.` : 'No Fabric definition changes.');
        break;
      }
      case 'publish': publish(); break;
      case 'verify': verifyRelease(); break;
      default: throw new Error('Expected classify, publish or verify.');
    }
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}

module.exports = { classify, nextTag, labelsAtMerge };
