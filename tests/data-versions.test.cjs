const assert = require('node:assert/strict');
const test = require('node:test');
const { classify, nextTag, labelsAtMerge } = require('../scripts/release/data-versions.cjs');

test('only definition changes get a single explicit version increment', () => {
  assert.equal(classify(false, ['documentation']), undefined);
  assert.equal(classify(true, ['patch', 'documentation']), 'patch');
  assert.throws(() => classify(true, []), /exactly one/);
  assert.throws(() => classify(true, ['major', 'patch']), /exactly one/);
  assert.throws(() => classify(false, ['patch']), /Remove/);
});

test('seeds the data component and increments its existing tags', () => {
  assert.equal(nextTag(undefined, 'major'), 'data-v0.1.0');
  assert.equal(nextTag('data-v1.2.3', 'major'), 'data-v2.0.0');
  assert.equal(nextTag('data-v1.2.3', 'minor'), 'data-v1.3.0');
  assert.equal(nextTag('data-v1.2.3', 'patch'), 'data-v1.2.4');
});

test('release classification uses labels at the matching merge, not present-day labels', () => {
  const timeline = [
    { event: 'labeled', label: { name: 'minor' } },
    { event: 'unlabeled', label: { name: 'minor' } },
    { event: 'labeled', label: { name: 'patch' } },
    { event: 'merged', commit_id: 'accepted' },
    { event: 'labeled', label: { name: 'major' } },
  ];
  assert.deepEqual(labelsAtMerge(timeline, 'accepted'), ['patch']);
  assert.throws(() => labelsAtMerge(timeline, 'other'), /Missing PR merge evidence/);
});
