import assert from 'node:assert/strict';
import { checkSummary } from '../../check_summary.mjs';
import { release } from '../../release.mjs';

const version = process.argv[2];
if (['0.2.0', '0.2.1'].includes(version)) {
  checkSummary('github');
} else if (['0.2.2', '0.2.3'].includes(version)) {
  const { capabilities } = release('github', version);
  const servers = capabilities.filter(c => c.kind === 'mcp');
  assert.deepEqual(servers.map(c => c.id), ['github']);
  assert.equal(servers[0].server.url, 'https://api.githubcopilot.com/mcp/');
  assert.equal(capabilities.find(c => c.kind === 'connector').declaration.authentication, 'oauth');
  assert.equal(capabilities.find(c => c.kind === 'skill').id, 'github-workflow');
}
