import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export function exercise(plugin, id, name, inputs) {
  const version = process.argv[2];
  const root = new URL('../src/plugins/' + plugin + '/' + version + '/', import.meta.url);
  const manifest = JSON.parse(readFileSync(new URL('../catalog/plugins/' + plugin + '/' + version + '.json', import.meta.url)));
  const entry = manifest.capabilities.find(c => c.id === id && c.kind === 'mcp');
  const config = JSON.parse(readFileSync(new URL(entry.path, root)));
  assert.equal(config.runtime.type, 'node');
  const requests = [
    { id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18' } },
    { method: 'notifications/initialized' },
    { id: 2, method: 'tools/list' },
    ...inputs.map((args, i) => ({ id: i + 3, method: 'tools/call', params: { name, arguments: args } })),
  ];
  const input = requests.map(r => JSON.stringify({ jsonrpc: '2.0', ...r }) + '\n').join('');
  const script = fileURLToPath(new URL(config.command, root));
  const { status, stdout, stderr } = spawnSync(process.execPath, [script, ...config.args], { input, encoding: 'utf8', timeout: 5000 });
  assert.equal(status, 0, stderr);
  const [init, list, ...results] = stdout.trim().split('\n').map(line => JSON.parse(line).result);
  assert.equal(init.serverInfo.version, version);
  assert.deepEqual(list.tools.map(t => t.name), [name]);
  assert.equal(list.tools[0].annotations.readOnlyHint, true);
  assert.equal(results.length, inputs.length);
  return results.map(r => r.isError ? null : JSON.parse(r.content[0].text));
}
