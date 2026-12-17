import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { workerSettings } from '../infra/worker-settings';

test('defaults to the measured worker profile', () => {
  assert.deepEqual(workerSettings(new App()), { memory: 3072, threads: 2 });
});

test('allows an explicit thread count at each memory size', () => {
  for (const memory of [3072, 3538, 4096, 5307]) {
    for (const threads of [1, 2, 3, 4]) {
      const app = new App({ context: { memory: String(memory), threads: String(threads) } });
      assert.deepEqual(workerSettings(app), { memory, threads });
    }
  }
});

test('preserves memory-only overrides', () => {
  const app = new App({ context: { memory: '5307' } });
  assert.equal(workerSettings(app).threads, 3);
});

test('rejects invalid overrides at synthesis', () => {
  for (const threads of ['0', '2.5', '7', 'slow']) {
    assert.throws(() => workerSettings(new App({ context: { threads } })), /threads/);
  }
  assert.throws(() => workerSettings(new App({ context: { memory: 'bogus' } })), /memory/);
});
