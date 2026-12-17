import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { exercise } from '../../local_analysis.mjs';
import { release } from '../../release.mjs';

const version = process.argv[2];
if (['0.2.0', '0.2.1'].includes(version)) {
  const checks = ['success', 'failure', 'skipped', 'timed_out', 'neutral'].map(conclusion =>
    ({ name: conclusion, status: 'completed', conclusion }));
  const pending = { name: 'build', status: 'in_progress', conclusion: null };
  const [result, invalid, empty] = exercise('github', 'github-checks', 'summarize_checks', [
    { checks: [...checks, pending] }, { checks: [{ ...pending, conclusion: 'success' }] }, { checks: [] },
  ]);
  assert.deepEqual(result, {
    total: 6, passed: ['success'], neutral: ['neutral'], skipped: ['skipped'],
    failed: ['failure', 'timed_out'].map(conclusion => ({ name: conclusion, conclusion })),
    pending: [{ name: 'build', status: 'in_progress' }],
  });
  assert.equal(invalid, null);
  assert.equal(empty, null);
} else if (['0.2.2', '0.2.3', '0.2.4', '0.3.0'].includes(version)) {
  const { capabilities } = release('github', version);
  const servers = capabilities.filter(c => c.kind === 'mcp');
  assert.deepEqual(servers.map(c => c.id), ['github']);
  assert.equal(servers[0].server.url, 'https://api.githubcopilot.com/mcp/');
  assert.equal(capabilities.find(c => c.kind === 'connector').declaration.authentication, 'oauth');
  assert.equal(capabilities.find(c => c.kind === 'skill').id, 'github-workflow');
}

if (['0.2.4', '0.3.0'].includes(version)) {
  const root = new URL(`../../../src/plugins/github/${version}/`, import.meta.url);
  const workflow = readFileSync(new URL('skills/github-workflow/SKILL.md', root), 'utf8');
  assert.match(workflow, /pull_request_read.*get_check_runs/);
}

if (version === '0.3.0') {
  const { capabilities, servers } = release('github', version);
  assert.deepEqual(servers, { github: { name: 'GitHub MCP', auth: 'oauth' } });
  assert.deepEqual(capabilities.filter(c => c.kind === 'connector').map(c => c.id), ['github']);
}
