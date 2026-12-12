import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const version = process.argv[2];
const root = new URL('../../../src/plugins/chatgpt-web/' + version + '/', import.meta.url);
const { live } = await import(new URL('server/live.mjs', root));

test('marketplace live MCP is app-only and returns a declarative page binding', () => {
  const manifest = JSON.parse(readFileSync(new URL('../../../catalog/plugins/chatgpt-web/' + version + '.json', import.meta.url)));
  const entry = manifest.capabilities.find(item => item.id === 'chat-session');
  const { command, args } = JSON.parse(readFileSync(new URL(entry.path, root)));
  const call = (id, input, name = 'chat_session') => ({ id, method: 'tools/call', params: { name, arguments: input } });
  const input = [
    { id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18' } },
    { method: 'notifications/initialized' }, { id: 2, method: 'tools/list' },
    call(3, { action: 'list' }), call(4, { action: 'list', url: 'https://example.org/' }),
    call(5, { action: 'describe' }, 'chat_archive'),
  ].map(msg => JSON.stringify({ ...msg, jsonrpc: '2.0' }) + '\n').join('');
  const script = fileURLToPath(new URL(command, root));
  const win = process.platform === 'win32';
  const result = spawnSync(win ? process.execPath : script, win ? [script, ...args] : args, { input, encoding: 'utf8', timeout: 5000 });
  assert.equal(result.status, 0, result.stderr);
  const replies = result.stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(replies[1].result.tools.map(tool => [tool.name, tool._meta.ui.visibility]), [['chat_session', ['app']]]);
  const snapshot = JSON.parse(replies[2].result.content[0].text);
  assert.deepEqual(replies[1].result.tools[0].inputSchema.properties.action.enum, ['list']);
  assert.equal(snapshot.browser.version, 1);
  assert.equal(snapshot.browser.origin, 'https://chatgpt.com');
  assert.deepEqual(snapshot.browser.sessions, ['/c/{session}', '/g/{project}/c/{session}']);
  assert.equal(snapshot.browser.project, '/g/g-p-{project}/project');
  assert.equal(snapshot.browser.selectors.editor, '#prompt-textarea');
  assert.deepEqual(snapshot.sessions, []);
  assert.equal(replies[3].result.isError, true);
  assert.equal(replies[4].error.code, -32602);
});

test('the live tool accepts no history, outgoing messages or control operations', () => {
  for (const input of [
    null, {}, { action: 'list', text: 'private' }, { action: 'list', scope: 'old' },
    { action: 'startSync' }, { action: 'read', sessionId: 'chat' }, { action: 'poll' },
    { action: 'respond', text: 'test' }, { action: 'send', text: 'test' },
  ]) assert.throws(() => live(input));
});
