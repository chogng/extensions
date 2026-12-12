import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { readFileSync } from 'node:fs';

const version = process.argv[2];
const root = new URL('../../../', import.meta.url);
const server = new URL(`src/plugins/chatgpt-web/${version}/server/`, root);
const { project } = await import(new URL('provider.mjs', server));

test('declares chat in the agent window', () => {
  const catalog = new URL(`catalog/plugins/chatgpt-web/${version}.json`, root);
  assert.deepEqual(JSON.parse(readFileSync(catalog, 'utf8')).uiTargets, ['agents']);
});

const call = (operation, data) => project({ version: 1, operation, data });

test('negotiates stdio MCP, waits for initialization and exposes one app-only tool', () => {
  const script = fileURLToPath(new URL('chatgpt-web.mjs', server));
  const requests = [
    { id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'test', version: '1' } } },
    { id: 2, method: 'tools/list' },
    { method: 'notifications/initialized' },
    { id: 3, method: 'tools/list' },
    { id: 4, method: 'tools/call', params: { name: 'chat_provider', arguments: { version: 1, operation: 'describe', data: {} } } },
    { id: 5, method: 'tools/call', params: { name: 'chat_provider', arguments: { version: 2, operation: 'describe', data: {} } } },
  ];
  const input = requests.map(request => JSON.stringify({ jsonrpc: '2.0', ...request }) + '\n').join('');
  const { status, stdout, stderr } = spawnSync(process.execPath, [script], { input, encoding: 'utf8' });
  assert.equal(status, 0, stderr);
  const replies = stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(replies.map(r => r.id), [1, 2, 3, 4, 5]);
  assert.equal(replies[0].result.protocolVersion, '2025-06-18');
  assert.equal(replies[1].error.code, -32600);
  const tools = replies[2].result.tools;
  assert.deepEqual(tools.map(tool => tool.name), ['chat_provider']);
  assert.deepEqual(tools[0]._meta.ui.visibility, ['app']);
  assert.deepEqual(JSON.parse(replies[3].result.content[0].text), {
    apiVersion: 1, sources: ['chatgpt', 'chatgpt-native'], draftModels: 'chatgpt',
  });
  assert.equal(replies[4].result.isError, true);
});

test('maps available presets to families and identifies Pro by lane, independent of title or position', () => {
  const base = { model_slug: 'fast', title: 'Fast' };
  const result = call('models', {
    default_model_slug: 'think',
    models: [
      { slug: 'fast' }, { slug: 'internal' },
      { slug: 'think', configurable_thinking_effort: true, thinking_efforts: [{ thinking_effort: 'high' }] },
    ],
    versions: [
      { id: 'hidden', enabled: false, display_text: 'Hidden', intelligence_presets: [{ ...base, id: 1 }] },
      { id: 'latest', display_text: 'GPT-6', intelligence_presets: [
        { ...base, id: 0, lane: 'pro', selected_display_title: '6 Maximum' },
        { ...base, id: 1, title: 'Pro', model_slug: 'think', thinking_effort: 'high' },
        { ...base, id: 2, preset_type: 'unavailable' }, { ...base, id: 3, model_slug: 'missing' },
        { ...base, id: 4, model_slug: 'think', thinking_effort: 'unsupported' },
        { ...base, id: 5, title: '' }, { ...base, id: 1 }, null,
      ] },
    ],
  });
  assert.equal(result.defaultModel, 'latest');
  assert.equal(result.models.length, 1);
  const [family] = result.models;
  assert.deepEqual(family.modelIds, ['fast', 'think']);
  assert.equal(family.defaultPreset, '1');
  assert.deepEqual(family.presets.map(p => [p.id, p.label, p.isPro, p.thinkingEffort]), [
    ['0', 'Maximum', true, undefined], ['1', 'Pro', false, 'high'],
  ]);
  assert.throws(() => call('models', { models: [], versions: [] }));
});

test('routes pagination, history and replies for both sources and rejects invalid input', () => {
  for (const [source, limit, format] of [['chatgpt', 50, 'graph'], ['chatgpt-native', 20, 'messages']]) {
    const page = call('catalog', { source, visibility: 'archived' });
    assert.equal(page.limit, limit);
    assert.equal(page.filters.limit, String(limit));
    assert.equal(page.filters.is_archived, 'true');
    assert.equal(page.filters.is_starred, undefined);
    assert.deepEqual(call('history', { source }), { format });
    for (const inProject of [false, true]) {
      assert.deepEqual(call('reply', { source, model: 'think', thinkingEffort: 'high', inProject }), {
        action: 'next', model: 'think', thinking_effort: 'high', supports_buffering: true,
        mode: inProject ? 'gizmo_interaction' : 'primary_assistant',
      });
    }
  }
  assert.throws(() => call('history', { source: 'ash' }));
  assert.throws(() => call('catalog', { source: 'chatgpt', visibility: 'all' }));
  assert.throws(() => call('reply', { source: 'chatgpt', model: 'think', inProject: true, thinkingEffort: 1 }));
  assert.throws(() => call('unknown', { source: 'chatgpt' }));
});
