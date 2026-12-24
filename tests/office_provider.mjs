import { release } from './release.mjs';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { createInterface } from 'node:readline';

export async function verifyProvider(plugin, application, format) {
  const root = resolve('src/plugins', plugin, process.argv[2]);
  const manifest = release(plugin, process.argv[2]);
  const connector = manifest.capabilities.find(cap => cap.kind === 'connector');
  const declaration = connector.declaration ?? JSON.parse(readFileSync(join(root, connector.path)));
  const { mcpServer } = declaration;
  assert.equal(declaration.id, connector.id);
  assert.equal(declaration.displayName, application);
  assert.equal(declaration.authentication, 'none');
  const agentOnly = (plugin === 'docs' ? ['0.10.1', '0.11.0', '0.12.0', '0.12.1', '0.12.2', '0.12.3', '0.13.0', '0.14.0'] : ['0.5.1', '0.6.0', '0.6.1', '0.6.2', '0.6.3', '0.7.0', '0.8.0']).includes(process.argv[2]);
  const expanded = agentOnly || process.argv[2] === (plugin === 'docs' ? '0.10.0' : '0.5.0');
  if (expanded) assert.deepEqual(manifest.uiTargets, agentOnly ? ['agents'] : ['ide', 'agents']);
  const namedLive = expanded || process.argv[2] === (plugin === 'docs' ? '0.9.0' : '0.4.0');
  if (namedLive || process.argv[2] === (plugin === 'docs' ? '0.8.0' : '0.3.0')) {
    const name = application.slice('Microsoft '.length);
    assert.equal(manifest.displayName, name);
    assert.equal(connector.id, namedLive ? 'document-provider' : name.toLowerCase());
    assert.equal(mcpServer, name.toLowerCase() + (namedLive ? '-live' : ''));
    const skills = manifest.capabilities.filter(cap => cap.kind === 'skill');
    assert.deepEqual(skills, [{ kind: 'skill', id: name.toLowerCase(), path: 'skills/' + name.toLowerCase() }]);
    const content = readFileSync(join(root, skills[0].path, 'SKILL.md'), 'utf8');
    assert.equal(content.split(/\r?\n/)[1], 'name: ' + name.toLowerCase());
  }
  const split = mcpServer !== 'document-provider';
  const wordTargeted = plugin === 'docs' && ['0.12.0', '0.12.1', '0.12.2', '0.12.3', '0.13.0', '0.14.0'].includes(process.argv[2]);
  const liveServer = manifest.capabilities.find(cap => cap.kind === 'mcp' && cap.id === mcpServer);
  const descriptor = liveServer.server ?? JSON.parse(readFileSync(join(root, liveServer.path)));
  assert.deepEqual(descriptor.runtime, { type: 'node', version: '>=20', dependencies: [] });
  const fileServer = manifest.capabilities.find(cap => cap.kind === 'mcp' && cap.id !== mcpServer && (cap.id.endsWith('-files') || !namedLive));
  const files = fileServer.server ?? JSON.parse(readFileSync(join(root, fileServer.path)));
  assert.equal(files.runtime.type, 'python');
  assert.equal(files.runtime.version, '~3.13.0');
  assert.deepEqual(files.runtime.dependencies.map(dep => dep.name).sort(), plugin === 'docs' ? ['lxml', ...(process.argv[2] === '0.14.0' ? ['pillow'] : []), 'python-docx', 'typing-extensions'] : plugin === 'sheets'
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
  const desktop = descriptor.extensions?.['io.github.chogng.ash']?.desktopAccess;
  const targeted = !!desktop || wordTargeted;
  let snapshot;
  let command = descriptor.command;
  if (desktop) {
    assert.equal(desktop.application, application.slice('Microsoft '.length) + '.Application');
    assert.equal(files.extensions?.['io.github.chogng.ash']?.desktopAccess, undefined);
    assert.ok(!desktop.modules.includes('ash-desktop.cjs'));
    snapshot = mkdtempSync(join(tmpdir(), 'office-test-'));
    for (const file of [descriptor.command, ...desktop.modules.map(name => 'server/' + name)]) {
      assert.doesNotMatch(readFileSync(join(root, file), 'utf8'), /child_process|powershell\.exe/i);
      copyFileSync(join(root, file), join(snapshot, file.split('/').at(-1)));
    }
    copyFileSync(join('tests', 'office_desktop.cjs'), join(snapshot, 'ash-desktop.cjs'));
    command = join(snapshot, descriptor.command.split('/').at(-1));
  }
  const preload = snapshot ? join(snapshot, 'ash-desktop.cjs') : resolve('tests/office_worker.cjs');
  const child = spawn(process.execPath, ['--require', preload,
    command, ...descriptor.args], { cwd: root, stdio: ['pipe', 'pipe', 'inherit'], timeout: 15000 });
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
    assert.deepEqual((await receive()).serverInfo, { name: namedLive ? mcpServer : plugin + '-provider', version: process.argv[2] });
    const { tools } = await receive();
    if (!split) assert.equal(tools.length, 1);
    assert.deepEqual(tools[0]._meta.ui.visibility, ['app']);
    const info = await call({ action: 'describe' });
    assert.equal(info.name, application);
    assert.equal(info.available, true);
    assert.equal(info.id, undefined);
    const doc = await call({ action: 'connect' });
    if (targeted) {
      assert.equal(info.scope, 'application');
      assert.equal(doc.kind, 'application');
      assert.equal(doc.name, undefined);
    } else assert.equal(doc.name, '测试');
    assert.match(doc.id, /^[0-9a-f]{64}$/u);
    const { id } = doc;
    if (split) {
      const read = { docs: 'read_document', sheets: 'read_range', slides: 'read_presentation' }[plugin];
      const edit = plugin === 'sheets' ? 'format_range' : 'format_text';
      assert.equal(tools.length - 1, expanded ? { docs: desktop ? 35 : targeted ? 34 : 33, sheets: desktop ? 20 : 19, slides: desktop ? 26 : 25 }[plugin] : { docs: 24, sheets: (namedLive || process.argv[2] === '0.3.0') ? 6 : 4, slides: (namedLive || process.argv[2] === '0.3.0') ? 14 : 5 }[plugin]);
      assert.deepEqual(tools[0].inputSchema.properties.action.enum, ['describe', 'connect', 'bind', 'disconnect']);
      if (desktop) {
        const declared = JSON.parse(readFileSync(join(root, 'plugin.json'))).extensions['io.github.chogng.ash'].servers[mcpServer].tools;
        assert.deepEqual(tools.slice(1).map(t => t.name).sort(), [...declared].sort());
      }
      const names = new Set();
      for (const tool of tools.slice(1)) {
        assert.match(tool.name, /^[a-z]+(_[a-z]+)+$/);
        assert.ok(!names.has(tool.name));
        names.add(tool.name);
        if (namedLive) assert.equal(tool._meta['ash/toolNamespace'], mcpServer.slice(0, -5));
        assert.deepEqual(tool._meta.ui.visibility, ['model']);
        const { properties, additionalProperties, required } = tool.inputSchema;
        assert.equal(additionalProperties, false);
        for (const key of ['id', 'name', 'input', 'action']) assert.ok(!(key in properties));
        for (const field of Object.values(properties)) assert.ok(field.type);
        if (desktop && tool.name === 'document_status') {
          assert.deepEqual(required, ['documents']);
          assert.equal(tool.annotations.readOnlyHint, true);
        } else if (targeted && tool.name === 'edit_documents') {
          assert.deepEqual(required, ['edits']);
          assert.deepEqual(properties.edits.items.required, ['document', 'revision', 'target', 'text']);
        } else {
          if (targeted) assert.ok(required.includes('document'));
          if (!tool.annotations.readOnlyHint) assert.ok(required.includes('revision'));
        }
      }
      const live = (name, args = {}, handle = id) => encode('tools/call', {
        name, arguments: targeted && !['edit_documents', 'document_status'].includes(name) ? { document: '测试', ...args } : args, _meta: { 'ash/document': handle },
      });
      const run = async (...args) => {
        child.stdin.write(live(...args));
        const reply = await receive();
        const text = reply.content[0].text;
        assert.ok(!text.includes(id));
        const data = JSON.parse(text);
        assert.equal(reply.isError, data.kind === 'batch' ? data.results.some(item => item.kind !== 'applied') : !['items', 'text', 'comments', 'revisions', 'applied'].includes(data.kind));
        return data;
      };
      if (desktop) {
        assert.equal((await run('document_status', { documents: ['测试'] })).kind, 'unavailable');
        assert.equal((await call({ action: 'authorize', application: 'Other.App', id })).kind, 'invalid');
        assert.equal((await call({ action: 'bind', id, grant: 'a'.repeat(64) })).kind, 'invalid');
        assert.equal((await call({ action: 'bind', id, threadId: 'forged' })).kind, 'invalid');
      }
      assert.equal((await run(read)).kind, 'unavailable');
      assert.equal((await call({ action: 'bind', id })).kind, 'bound');
      if (desktop) {
        assert.equal((await run('document_status', { documents: [] })).kind, 'invalid');
        assert.deepEqual((await run('document_status', { documents: ['测试'] })).documents, [{ document: '测试', state: 'live' }]);
        if (plugin === 'sheets') {
          for (const range of ['[Other.xlsx]Sheet!A1', 'A1:A1025', 'B2:A1']) {
            assert.equal((await run(read, { range })).kind, 'invalid');
          }
        }
      }
      assert.equal((await run(read, {}, 'wrong')).kind, 'unavailable');
      assert.equal((await run(read, { id })).kind, 'invalid');
      assert.equal((await call({ action: 'read', id, offset: 0 })).kind, 'invalid');
      child.stdin.write(live(read) + live(read));
      const pages = [await result(), await result()];
      assert.deepEqual(pages.map(p => p.kind).sort(), ['busy', 'text']);
      const first = pages.find(p => p.kind === 'text');
      assert.equal(first.next_offset, 29999);
      assert.equal(first.operations, undefined);
      const { revision } = first;
      if (desktop) {
        const second = await call({ action: 'connect' });
        assert.equal((await call({ action: 'bind', id: second.id })).kind, 'bound');
        const other = await run(read, {}, second.id);
        assert.equal(other.kind, 'text');
        assert.notEqual(other.revision, revision);
        assert.equal((await run(edit, { ...format, revision }, second.id)).kind, 'conflict');
        assert.equal((await call({ action: 'disconnect', id: second.id })).kind, 'disconnected');
        assert.equal((await run(read, {}, second.id)).kind, 'unavailable');
        assert.equal((await call({ action: 'bind', id: second.id })).kind, 'unavailable');
      }
      if (targeted) {
        assert.equal((await run(read, { document: undefined })).kind, 'invalid');
        const other = await run(read, { document: '另一个' });
        assert.notEqual(other.revision, revision);
        assert.equal((await run(edit, { ...format, document: '另一个', revision })).kind, 'conflict');
        if (plugin === 'docs') {
          const replace = { document: '另一个', target: '末尾', text: 'changed', revision };
          assert.equal((await run('replace_text', replace)).kind, 'conflict');
          const batch = await run('edit_documents', { edits: [
            { ...replace, revision: other.revision }, { ...replace, document: '测试', revision: other.revision },
          ] });
          assert.deepEqual(batch.results.map(item => item.kind), ['applied', 'conflict']);
        }
      }
      assert.equal((await run(read, { offset: first.next_offset, revision })).content, '🍐末尾');
      assert.equal((await run(edit, { ...format, revision: '0'.repeat(64) })).kind, 'conflict');
      assert.equal((await run(edit, { ...format, revision, bold: 1 })).kind, 'invalid');
      assert.equal((await run(edit, { ...format, revision, id })).kind, 'invalid');
      assert.deepEqual(await run(edit, { ...format, revision }), { kind: 'applied', saved: false });
      assert.equal((await run(edit, { ...format, revision })).kind, 'conflict');
      if (expanded) {
        const search = plugin === 'sheets' ? 'find_cells' : 'find_text';
        const params = { revision, query: '末尾' };
        assert.equal((await run(search, params)).kind, 'conflict');
        params.revision = (await run(read)).revision;
        assert.equal((await run(search, { ...params, query: '' })).kind, 'invalid');
        assert.equal((await run(search, { ...params, start: 0 })).kind, 'invalid');
        const found = await run(search, params);
        assert.equal(found.kind, 'items');
        assert.equal(found.revision, params.revision);
        const get = async (name, args = {}) => (await run(name, { revision: params.revision, ...args })).items;
        if (plugin === 'docs') {
          assert.deepEqual(found.items, [{ start: 30001, end: 30003 }]);
          assert.equal((await get('list_paragraphs'))[0].end, 30003);
          assert.equal((await get('document_statistics'))[0].characters, 30002);
          assert.equal((await get(search, { query: 'aa', start: 51 }))[0].start, 50);
        } else if (plugin === 'sheets') {
          assert.deepEqual(found.items, [{ address: 'A1' }]);
          assert.deepEqual(await get('find_duplicates'), [{ addresses: ['B1', 'B2'] }]);
          assert.equal((await get('summarize_range'))[1].sum, 12);
          assert.equal((await get('list_formulas'))[0].address, 'B2');
        } else {
          assert.deepEqual(found.items, [{ slide: 1, shapeId: 3, row: 1, column: 1 }]);
          assert.equal((await get('list_slides'))[0].preview, 'Title');
          assert.equal((await get('list_shapes', { slide: 1 })).length, 2);
        }
      }
      if (plugin === 'docs') {
        for (const key of ['comments', 'revisions']) assert.equal((await run('list_' + key)).kind, key);
        for (const [tool, input] of [
          ['replace_text', { target: '末尾', text: 'end' }], ['delete_text', { target: '末尾' }],
          ['append_text', { text: 'more' }], ['batch_edit_text', { changes: [{ start: 30001, end: 30003, text: 'end' }] }],
        ]) {
          const page = await run(read);
          assert.equal((await run(tool, { revision: page.revision, ...input })).kind, 'applied');
        }
      }
      assert.equal((await call({ action: 'disconnect', id })).kind, 'disconnected');
      if (desktop) assert.equal((await run('document_status', { documents: ['测试'] })).kind, 'unavailable');
      assert.equal((await run(read)).kind, 'unavailable');
      return;
    }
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
    const [status] = await exit;
    if (snapshot) rmSync(snapshot, { recursive: true });
    assert.equal(status, 0);
  }
}
