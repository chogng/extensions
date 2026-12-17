import assert from 'node:assert/strict';
import { exercise } from './local_analysis.mjs';

export function checkSummary(plugin) {
  const checks = ['success', 'failure', 'skipped', 'timed_out', 'neutral'].map(conclusion =>
    ({ name: conclusion, status: 'completed', conclusion }));
  const pending = { name: 'build', status: 'in_progress', conclusion: null };
  const [result, invalid, empty] = exercise(plugin, 'github-checks', 'summarize_checks', [
    { checks: [...checks, pending] }, { checks: [{ ...pending, conclusion: 'success' }] }, { checks: [] },
  ]);
  assert.deepEqual(result, {
    total: 6, passed: ['success'], neutral: ['neutral'], skipped: ['skipped'],
    failed: ['failure', 'timed_out'].map(conclusion => ({ name: conclusion, conclusion })),
    pending: [{ name: 'build', status: 'in_progress' }],
  });
  assert.equal(invalid, null);
  assert.equal(empty, null);
}
