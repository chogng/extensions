import assert from 'node:assert/strict';
import { exercise } from '../../local_analysis.mjs';

if (['1.2.0', '1.2.1', '1.2.2', '1.2.3'].includes(process.argv[2])) {
  const issues = [[], ['A-3'], ['A-2'], ['A-2', 'B-1'], ['A-5']].map((blockedBy, i) =>
    ({ id: 'A-' + (i + 1), blockedBy }));
  const [result, duplicate, invalid] = exercise('linear', 'linear-dependencies', 'analyze_dependencies', [
    { issues }, { issues: [...issues, issues[0]] }, { issues: [{ id: 'A', blockedBy: 'B' }] },
  ]);
  assert.deepEqual(result, {
    ready: ['A-1'], cyclic: ['A-2', 'A-3', 'A-5'], missing: ['B-1'], blocked: issues.slice(1),
  });
  assert.equal(duplicate, null);
  assert.equal(invalid, null);
}
