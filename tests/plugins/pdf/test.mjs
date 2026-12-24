import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = new URL('../../../src/plugins/pdf/' + (process.argv[2] ?? '0.2.1') + '/', import.meta.url);
const json = file => JSON.parse(readFileSync(new URL(file, root)));
const server = json('mcp.json').mcpServers.pdf;
const manifest = json('plugin.json').extensions['io.github.chogng.ash'].servers.pdf;

const hasOCR = manifest.tools.includes('ocr');

function exchange(...requests) {
  return runServer('', requests);
}

function runServer(runtime, requests) {
  const lines = requests.map(([method, params], id) => JSON.stringify({ jsonrpc: '2.0', method, params, id }));
  const run = spawnSync(process.execPath, [fileURLToPath(new URL(server.command, root))], {
    env: { ...process.env, ASH_FILE_RUNTIME: runtime },
    input: lines.join('\n') + '\n', encoding: 'utf8', timeout: 40000,
  });
  assert.equal(run.status, 0, run.stderr);
  const replies = run.stdout.trim().split('\n').map(line => JSON.parse(line));
  replies.sort((a, b) => a.id - b.id);
  assert.deepEqual(replies.map(reply => reply.id), requests.map((_, index) => index));
  return replies;
}

const read = { path: '/never-open-this.pdf', page: 3, render: true, expected_sha256: null };
const bounds = { x: 0, y: 0.2, width: 0.5, height: 0.3 };
const note = { kind: 'note', contents: 'See p. 4', bounds };
const annotate = { path: read.path, page: 3, expected_sha256: 'a'.repeat(64), edit: note };
const call = (name, args) => ['tools/call', { name, arguments: args }];

test('the managed server publishes only the declared tools and their distinct permissions', () => {
  const [init, list] = exchange(['initialize', { protocolVersion: '2025-06-18' }], ['tools/list']);
  assert.equal(init.result.protocolVersion, '2025-06-18');
  assert.equal(init.result.serverInfo.version, json('plugin.json').version);
  assert.deepEqual(manifest.runtime.dependencies.map(dep => dep.name),
    hasOCR ? ['tesseract.js-core', '@tesseract.js-data/chi_sim', '@tesseract.js-data/eng'] : []);
  const files = json('plugin.json').extensions['io.github.chogng.ash'].metadata['ash/file-tools'];
  assert.deepEqual(files.pdf, { version: 1, runtime: 'pdfium', tools: { read: 'read', annotate: 'write', ...(hasOCR && { ocr: 'read' }) } });
  assert.deepEqual(list.result.tools.map(tool => tool.name), manifest.tools);
  assert.deepEqual(list.result.tools.map(tool => tool.annotations.readOnlyHint), hasOCR ? [true, false, true] : [true, false]);
  for (const { inputSchema } of list.result.tools) {
    assert.equal(inputSchema.additionalProperties, false);
    assert.deepEqual(inputSchema.required, Object.keys(inputSchema.properties));
  }
});

test('plain MCP callers cannot select a file or a worker', () => {
  for (const { result } of exchange(call('read', read), call('annotate', annotate))) {
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /authorized Ash file snapshot/);
  }
});

test('the server drives the worker and returns standard text and image content', { skip: process.platform === 'win32' }, t => {
  const dir = mkdtempSync(join(tmpdir(), 'ash-file-tool-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const worker = join(dir, 'worker');
  const input = join(dir, 'input');
  const output = join(dir, 'output');
  const digest = value => createHash('sha256').update(value).digest('hex');
  writeFileSync(input, 'original');
  writeFileSync(worker, `#!/usr/bin/env node
const fs = require('node:fs');
const crypto = require('node:crypto');
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
if (process.argv[2] !== '--pdf-worker-protocol=2') process.exit(1);
const { source, source_sha256, operation: { Page: p } } = JSON.parse(fs.readFileSync(0, 'utf8'));
if (hash(fs.readFileSync(source)) !== source_sha256 || p.area !== 'Page') process.exit(1);
const image = p.output === 'Image' ? (p.dimension === 1600 ? 'x'.repeat(1024 * 1024) : 'png') : '';
if (image) fs.writeFileSync(p.image, image);
const changed = JSON.stringify(p.edit);
if (p.modified) fs.writeFileSync(p.modified, changed);
console.log(JSON.stringify({Ok: {Page: { page: p.page, pageCount: 8, text: String(p.dimension),
  sha256: p.modified ? hash(changed) : source_sha256, imageSize: image.length, imageSha256: hash(image),
  annotations: [], textTruncated: false, annotationsTruncated: false }}}));
`, { mode: 0o700 });
  function invoke(name, args, target = null) {
    const request = call(name, { ...args, path: input });
    request[1]._meta = { 'ash/file': { version: 1, output: target } };
    return runServer(worker, [request])[0].result;
  }
  const page = invoke('read', read);
  assert.equal(page.isError, undefined, JSON.stringify(page));
  assert.equal(JSON.parse(page.content[0].text).sha256, digest('original'));
  assert.equal(JSON.parse(page.content[0].text).text, '1024', 'oversized PNG should be rendered again');
  assert.deepEqual(page.content[1], { type: 'image', data: 'cG5n', mimeType: 'image/png' });
  assert.equal(invoke('read', { ...read, render: false }).content.length, 1);
  assert.equal(invoke('read', read, output).isError, true);
  assert.equal(invoke('annotate', annotate, input).isError, true);
  assert.match(invoke('annotate', annotate, output).content[0].text, /version changed/);
  for (const edit of [note, { ...note, kind: 'highlight' }, { kind: 'update', index: 2, contents: 'new' }, { kind: 'delete', index: 0 }]) {
    const result = invoke('annotate', { ...annotate, expected_sha256: digest('original'), edit }, output);
    assert.equal(result.isError, undefined);
    assert.deepEqual(JSON.parse(readFileSync(output)), edit);
    assert.equal(JSON.parse(result.content[0].text).sha256, digest(JSON.stringify(edit)));
    assert.equal(readFileSync(input, 'utf8'), 'original');
  }
});

test('no request is emitted for an invalid page, digest, extra property or edit', () => {
  const requests = [
    ...[{ path: ' ' }, { page: 0 }, { page: 1.2 }, { render: 'true' }, { expected_sha256: 'bad' }, { edit: note }]
      .map(change => call('read', { ...read, ...change })),
    call('annotate', { ...annotate, expected_sha256: null }),
    ...[{ ...note, kind: 'ink' }, { kind: 'delete', index: -1 }, { kind: 'update', index: 0 },
      { ...note, bounds: { ...bounds, x: 1 } }, { ...note, bounds: { ...bounds, width: 0 } }]
      .map(edit => call('annotate', { ...annotate, edit })),
  ];
  for (const { result } of exchange(...requests)) assert.equal(result.isError, true);
  assert.equal(exchange(call('unlisted', read))[0].error.code, -32602);
});

test('OCR only accepts supported languages and read-only snapshots', { skip: !hasOCR }, () => {
  const args = { path: read.path, page: 1, language: 'chi_sim+eng', expected_sha256: null };
  for (const change of [{ language: '../eng' }, { language: 'fra' }, { page: 0 }, { render: true }]) {
    const [{ result }] = exchange(call('ocr', { ...args, ...change }));
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /operation arguments/);
  }
  assert.match(exchange(call('ocr', args))[0].result.content[0].text, /authorized Ash file snapshot/);
});

test('image-only PDF supports Chinese, English, mixed OCR and a blank page', {
  skip: !hasOCR || !process.env.ASH_TEST_PDF_WORKER,
}, t => {
  const dir = mkdtempSync(join(tmpdir(), 'ash-file-tool-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'input');
  const bytes = readFileSync(new URL('./scan.pdf', import.meta.url));
  writeFileSync(path, bytes);
  const sha = createHash('sha256').update(bytes).digest('hex');
  function invoke(name, page, options, expected_sha256 = sha) {
    const request = call(name, { path, page, expected_sha256, ...options });
    request[1]._meta = { 'ash/file': { version: 1, output: null } };
    return runServer(process.env.ASH_TEST_PDF_WORKER, [request])[0].result;
  }
  const parse = result => {
    assert.ok(!result.isError, JSON.stringify(result));
    const value = JSON.parse(result.content[0].text);
    assert.equal(value.sha256, sha);
    assert.equal(value.page_count, 2);
    return value;
  };
  assert.equal(parse(invoke('read', 1, { render: false })).text.trim(), '');
  for (const language of ['chi_sim+eng', 'eng', 'chi_sim']) {
    const value = parse(invoke('ocr', 1, { language }));
    if (language !== 'eng') assert.match(value.text, /中文测试/);
    if (language !== 'chi_sim') assert.match(value.text, /English Report 2026/);
    assert.equal(value.language, language);
    assert.equal(value.text_truncated, false);
    assert.ok(value.confidence > 0 && value.confidence <= 100);
  }
  const blank = parse(invoke('ocr', 2, { language: 'eng' }, null));
  assert.equal(blank.text, '');
  assert.equal(blank.confidence, null);
  assert.equal(invoke('ocr', 1, { language: 'eng' }, '0'.repeat(64)).isError, true);
  assert.equal(invoke('ocr', 3, { language: 'eng' }).isError, true);
  assert.deepEqual(readFileSync(path), bytes);
});
