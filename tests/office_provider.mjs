import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { createInterface } from 'node:readline';

export async function verifyProvider(plugin, application, format) {
  const root = resolve('src/plugins', plugin, process.argv[2]);
  const descriptor = JSON.parse(readFileSync(join(root, 'mcp/document-provider.json')));
  assert.deepEqual(descriptor.runtime, { type: 'node', version: '>=20', dependencies: [] });
  const files = JSON.parse(readFileSync(join(root, 'mcp', plugin + '.json')));
  assert.equal(files.runtime.type, 'python');
  assert.equal(files.runtime.version, '~3.13.0');
  assert.deepEqual(files.runtime.dependencies.map(dep => dep.name).sort(), plugin === 'sheets'
    ? ['et-xmlfile', 'openpyxl']
    : ['lxml', 'pillow', 'python-pptx', 'typing-extensions', 'xlsxwriter']);
  for (const { name, artifacts } of files.runtime.dependencies) {
    const native = name === 'lxml' || name === 'pillow';
    const targets = native ? ['x86_64', 'aarch64'].flatMap(arch =>
      ['pc-windows-msvc', 'apple-darwin', 'unknown-linux-gnu', 'unknown-linux-musl'].map(os => arch + '-' + os)
    ) : ['any'];
    assert.deepEqual(artifacts.map(file => file.target).sort(), targets.sort(), name);
    for (const file of artifacts) {
      assert.match(file.wheel, native ? /-cp313-cp313-/ : /-(?:py2\.)?py3-none-any\.whl$/);
    }
  }
  const child = spawn(process.execPath, ['--require', resolve('tests/office_worker.cjs'),
    descriptor.command, ...descriptor.args], { cwd: root, stdio: ['pipe', 'pipe', 'inherit'], timeout: 15000 });
  const exit = once(child, 'exit');
  const replies = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let sequence = 0;
  const encode = (method, params) => JSON.stringify({ jsonrpc: '2.0', id: ++sequence, method, params }) + '\n';
  const invoke = args => encode('tools/call', { name: 'document_provider', arguments: args });
  const receive = async () => {
    const { value, done } = await replies.next();
    assert.equal(done, false, 'unexpected exit from ' + plugin);
    return JSON.parse(value).result;
  };
  const result = async () => JSON.parse((await receive()).content[0].text);
  const call = args => {
    child.stdin.write(invoke(args));
    return result();
  };
  try {
    child.stdin.write(encode('initialize', { protocolVersion: '2025-06-18' }) + encode('tools/list', {}));
    assert.deepEqual((await receive()).serverInfo, { name: plugin + '-provider', version: process.argv[2] });
    const { tools } = await receive();
    assert.equal(tools.length, 1);
    assert.deepEqual(tools[0]._meta.ui.visibility, ['app']);
    assert.equal((await call({ action: 'describe' })).name, application);
    const doc = await call({ action: 'connect' });
    assert.equal(doc.name, '测试');
    assert.match(doc.id, /^[0-9a-f]{64}$/u);
    const { id } = doc;
    const read = { action: 'read', id, offset: 0 };
    child.stdin.write(invoke(read) + invoke(read));
    const responses = [await result(), await result()];
    assert.deepEqual(responses.map(r => r.kind).sort(), ['busy', 'text']);
    const first = responses.find(r => r.kind === 'text');
    assert.equal(first.more, true);
    assert.equal(first.content, 'a'.repeat(29999));
    assert.equal(first.details.count, 1);
    assert.ok(first.instructions.length <= 512);
    assert.ok(first.operations.some(op => op.name === 'format'));
    const { revision } = first;
    const second = await call({ ...read, offset: first.content.length, revision });
    assert.equal(second.content, '🍐末尾');
    assert.equal(second.more, false);
    assert.equal(second.operations, undefined);
    assert.equal((await call(read)).revision, revision);
    const edit = { action: 'apply', id, revision, name: 'format', input: format };
    assert.equal((await call({ ...edit, revision: '0'.repeat(64) })).kind, 'conflict');
    assert.equal((await call({ ...edit, name: 'save' })).kind, 'invalid');
    assert.equal((await call({ ...edit, input: { ...format, bold: 1 } })).kind, 'invalid');
    assert.equal((await call({ action: 'edit', id, revision, changes: [] })).kind, 'invalid');
    assert.deepEqual(await call(edit), { kind: 'applied', saved: false });
    assert.equal((await call(edit)).kind, 'conflict');
    assert.equal((await call({ action: 'disconnect', id })).kind, 'disconnected');
    assert.equal((await call(read)).kind, 'unavailable');
  } finally {
    child.stdin.end();
    assert.equal((await exit)[0], 0);
  }
}
