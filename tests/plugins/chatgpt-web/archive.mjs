import { release } from '../../release.mjs';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const version = process.argv[2];
const root = new URL(`../../../src/plugins/chatgpt-web/${version}/`, import.meta.url);
const { archive } = await import(new URL('server/archive.mjs', root));
const key = 'd9b835b8-09e4-4865-a983-9e16c59de565';
const node = (parent, role, ...parts) => ({ parent, message: { author: { role }, content: { content_type: 'text', parts } } });
const conversation = {
  id: key, title: 'Imported', project: { id: 'p1', name: 'Documents' }, update_time: 1700.125,
  current_node: 'answer', url: 'https://invalid.example/wrong', mapping: {
    root: { parent: null }, system: node('root', 'system', 'private'),
    question: node('system', 'user', 'What is this?'), first: node('question', 'assistant', 'replaced'),
    call: node('question', 'tool', 'internal'), answer: node('call', 'assistant', '这是一份文档。', { url: 'untrusted' }, 'Second paragraph'),
  },
};
function append(transferId, value) {
  return { action: 'append', index: 0, transferId, final: true, data: Buffer.from(JSON.stringify(value)).toString('base64') };
}
function convert(value) {
  const transferId = randomUUID();
  const { bytes } = archive(append(transferId, value));
  const data = archive({ action: 'read', transferId, index: 0 }).data;
  const decoded = Buffer.from(data, 'base64');
  assert.equal(decoded.length, bytes);
  assert.throws(() => archive({ action: 'read', transferId, index: 0 }));
  return JSON.parse(decoded.toString());
}

test('the declared command provides a local app-only MCP archive reader and consumes exported JSON', () => {
  const manifest = release('chatgpt-web', version);
  assert.equal(manifest.id, version === '1.1.0' ? 'marketplace/chatgpt-web' : 'ash/chatgpt-web');
  assert.equal(manifest.version, version);
  assert.deepEqual(manifest.uiTargets, ['agents']);
  assert.deepEqual(manifest.capabilities.map(c => [c.kind, c.id]), [['mcp', 'chat-archive'], ['mcp', 'chat-session'],
    ...(['1.2.0', '1.2.1', '1.2.2', '1.2.3'].includes(version) ? [['mcp', 'chat-search']] : [])]);
  if (manifest.servers) {
    assert.deepEqual(manifest.servers['chat-archive'].tools, []);
    assert.deepEqual(manifest.servers['chat-session'].tools, []);
    assert.deepEqual(manifest.servers['chat-search'].tools, ['search_export']);
  }
  const [entry] = manifest.capabilities;
  const { command, args } = entry.server ?? JSON.parse(readFileSync(new URL(entry.path, root)));
  const transferId = randomUUID();
  const call = (id, input) => ({ id, method: 'tools/call', params: { name: 'chat_archive', arguments: input } });
  const requests = [
    { id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18' } },
    { method: 'notifications/initialized' },
    { id: 2, method: 'tools/list' },
    call(3, { action: 'describe' }),
    call(4, append(transferId, [conversation])),
    call(5, { action: 'read', transferId, index: 0 }),
    call(6, { action: 'append', path: '/never-read' }),
  ];
  const input = requests.map(item => JSON.stringify({ jsonrpc: '2.0', ...item }) + '\n').join('');
  const script = fileURLToPath(new URL(command, root));
  const { status, stdout, stderr } = spawnSync(process.platform === 'win32' ? process.execPath : script,
    process.platform === 'win32' ? [script, ...args] : args, { cwd: root, input, encoding: 'utf8' });
  assert.equal(status, 0, stderr);
  const replies = stdout.trim().split('\n').map(line => JSON.parse(line).result);
  assert.equal(replies[0].serverInfo.version, version);
  assert.deepEqual(replies[1].tools.map(tool => [tool.name, tool._meta.ui.visibility]), [['chat_archive', ['app']]]);
  assert.deepEqual(JSON.parse(replies[2].content[0].text), { version: 1, homepage: 'https://chatgpt.com/' });
  const result = JSON.parse(Buffer.from(JSON.parse(replies[4].content[0].text).data, 'base64').toString());
  assert.deepEqual(result, {
    projects: [{ id: 'p1', title: 'Documents' }],
    sessions: [{ id: key, title: 'Imported', projectId: 'p1', updatedAt: 1700125, path: '/c/' + key,
      messages: [{ id: 'question', role: 'user', text: 'What is this?' }, { id: 'answer', role: 'assistant', text: '这是一份文档。\nSecond paragraph' }] }],
  });
  assert.equal(replies[5].isError, true);
});

test('custom GPTs and malformed web IDs do not create guessed projects or links', () => {
  const c = { ...conversation, project: null, gizmo_id: 'g-custom', id: '//untrusted' };
  const result = convert([c, { ...c, id: 'local', gizmo_id: 'g-p-123' }]);
  assert.deepEqual(result.projects, [{ id: 'g-p-123', title: 'g-p-123' }]);
  assert.equal(result.sessions[0].projectId, undefined);
  assert.equal(result.sessions[0].path, undefined);
  assert.equal(result.sessions[1].projectId, 'g-p-123');
});

test('the latest matching project title survives reversed pages, stale joins and explicit removal', () => {
  const nested = { gizmo: { gizmo: { id: 'p1', display: { name: 'Renamed' } } } };
  const current = { ...conversation, update_time: null, updated_at: '2026-08-09T10:11:12Z', project: nested };
  const previous = { ...conversation, id: 'earlier', project: { id: 'p1', name: 'Old name' } };
  for (const rows of [[current, previous], [previous, current]]) {
    const result = convert([...rows, { ...current, id: 'moved', project_id: 'p2' },
      { ...current, id: 'detached', project_id: null }]);
    assert.deepEqual(result.projects, [{ id: 'p1', title: 'Renamed' }, { id: 'p2', title: 'p2' }]);
    assert.deepEqual(result.sessions.map(s => s.projectId), ['p1', 'p1', 'p2', undefined]);
    assert.equal(result.sessions.find(s => s.id === key).updatedAt, Date.parse(current.updated_at));
  }
});

test('long conversations keep the active branch in order and exclude detached messages', () => {
  const mapping = { other: node(null, 'assistant', 'unrelated') };
  for (let i = 0; i < 1100; i++) mapping['m' + i] = node(i ? 'm' + (i - 1) : null, i % 2 ? 'assistant' : 'user', String(i));
  const { sessions } = convert([{ ...conversation, mapping, current_node: 'm1099' }]);
  assert.deepEqual(sessions[0].messages.map(m => m.text), Array.from({ length: 1100 }, (_, i) => String(i)));
});

test('hidden, tool and addressed messages are omitted even in a cycle', () => {
  const mapping = {
    visible: node('hidden', 'user', 'hi'), hidden: node('addressed', 'user', 'internal'),
    addressed: node('visible', 'assistant', 'function'),
  };
  mapping.hidden.message.metadata = { is_visually_hidden_from_conversation: true };
  mapping.addressed.message.recipient = 'tool';
  const result = convert([{ ...conversation, mapping, current_node: 'visible' }]);
  assert.deepEqual(result.sessions[0].messages, [{ id: 'visible', role: 'user', text: 'hi' }]);
});

test('invalid data is rejected and cannot leave a stale transfer', () => {
  for (const value of [[], {}, [conversation, conversation], [{ ...conversation, current_node: 'missing' }], [{ mapping: {} }]]) {
    assert.throws(() => convert(value));
  }
  assert.equal(convert([conversation]).sessions.length, 1);
  assert.throws(() => archive({ action: 'describe', extra: true }));
  assert.throws(() => archive({ action: 'append', transferId: randomUUID(), index: 0, data: 'not-valid', final: true }));
  assert.throws(() => archive({ action: 'read', transferId: 'not-a-uuid', index: 0 }));
});

test('page order, UTF-8 byte boundaries, cancellation and concurrent readers are isolated', () => {
  const transferId = randomUUID();
  const other = randomUUID();
  const answer = '你好 🌍'.repeat(16000);
  const input = Buffer.from(JSON.stringify([{ ...conversation, mapping: { answer: node(null, 'assistant', answer) } }]));
  const page = 131072;
  const start = { action: 'append', index: 0, final: false, transferId, data: input.subarray(0, page).toString('base64') };
  assert.deepEqual(archive(start), { next: 1 });
  assert.throws(() => archive({ ...start, transferId: other }));
  archive({ action: 'discard', transferId: other });
  const { bytes } = archive({ ...start, index: 1, final: true, data: input.subarray(page).toString('base64') });
  assert.ok(bytes > page);
  assert.throws(() => archive({ action: 'read', transferId: other, index: 0 }));
  const parts = [0, 1].map(index => Buffer.from(archive({ action: 'read', transferId, index }).data, 'base64'));
  assert.equal(JSON.parse(Buffer.concat(parts).toString()).sessions[0].messages[0].text, answer);
  archive(start);
  archive({ action: 'discard', transferId });
  assert.throws(() => archive({ ...start, index: 1 }));
  archive(start);
  assert.throws(() => archive({ ...start, index: 3 }));
  assert.equal(convert([conversation]).sessions.length, 1);
});

if (['1.2.0', '1.2.1', '1.2.2', '1.2.3'].includes(version)) test('export search isolates current branch, paginates and rejects other files', async t => {
  const { exercise } = await import('../../local_analysis.mjs');
  const { mkdtempSync, writeFileSync, rmSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const dir = mkdtempSync(join(tmpdir(), 'chat-search-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'conversations-001.json');
  const data = JSON.stringify(Array.from({ length: 21 }, (_, i) => ({ ...conversation, id: String(i) })));
  writeFileSync(path, data);
  writeFileSync(join(dir, 'other.json'), data);
  const [hits, tail, hidden, detached, role, bad] = exercise('chatgpt-web', 'chat-search', 'search_export', [
    { path, query: '文档' }, { path, query: '文档', start: 21 }, { path, query: 'private' },
    { path, query: 'replaced' }, { path, query: '文档', role: 'user' }, { path: join(dir, 'other.json'), query: '文档' },
  ]);
  assert.equal(hits.matches.length, 20);
  assert.equal(hits.next_start, 21);
  assert.equal(tail.matches[0].conversation, '20');
  assert.equal(tail.next_start, null);
  for (const result of [hidden, detached, role]) assert.deepEqual(result.matches, []);
  assert.equal(bad, null);
});
