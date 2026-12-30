import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = new URL('../../../src/plugins/pdf/' + (process.argv[2] ?? '0.5.0') + '/', import.meta.url);
const json = file => JSON.parse(readFileSync(new URL(file, root)));
const server = json('mcp.json').mcpServers.pdf;
const manifest = json('plugin.json').extensions['io.github.chogng.ash'].servers.pdf;

const hasOCR = manifest.tools.includes('ocr');
const hasSearch = manifest.tools.includes('search');

function exchange(...requests) {
  return runServer('', requests);
}

function runServer(runtime, requests, nodeArgs = []) {
  const lines = requests.map(([method, params], id) => JSON.stringify({ jsonrpc: '2.0', method, params, id }));
  const run = spawnSync(process.execPath, [...nodeArgs, fileURLToPath(new URL(server.command, root))], {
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
  assert.deepEqual(files.pdf, { version: 1, runtime: 'pdfium', tools: { read: 'read',
    ...(hasSearch && { search: 'read' }), annotate: 'write', ...(hasOCR && { ocr: 'read' }) } });
  assert.deepEqual(list.result.tools.map(tool => tool.name), manifest.tools);
  assert.deepEqual(list.result.tools.map(tool => tool.annotations.readOnlyHint), manifest.tools.map(name => name !== 'annotate'));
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

test('the server drives the worker and returns standard text and image content', t => {
  const dir = mkdtempSync(join(tmpdir(), 'ash-file-tool-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const worker = join(dir, 'worker.cjs');
  // Windows does not honor a script's shebang. Only the fake worker needs a
  // Node launcher. Keep the real PDFium tests on the normal executable path.
  const launcher = process.platform === 'win32' ? ['--require', fileURLToPath(new URL('./node-worker.cjs', import.meta.url))] : [];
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
    return runServer(worker, [request], launcher)[0].result;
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
  const first = parse(invoke('read', 1, { render: false }));
  assert.equal(first.text.trim(), '');
  if (hasSearch) {
    assert.equal(first.ocr_hint, 'no_native_text');
    const scanned = parse(invoke('search', undefined, {
      query: '2026', cursor: null, match_case: false, whole_word: false,
    }));
    assert.deepEqual(scanned.empty_pages, [1, 2]);
    assert.deepEqual(scanned.sparse_image_pages, []);
    assert.deepEqual(scanned.matches, []);
  }
  for (const language of ['chi_sim+eng', 'eng', 'chi_sim']) {
    const value = parse(invoke('ocr', 1, { language }));
    if (language !== 'eng') assert.match(value.text, /中文测试/);
    if (language !== 'chi_sim') assert.match(value.text, /English Report 2026/);
    assert.equal(value.language, language);
    assert.equal(value.text_truncated, false);
    assert.ok(value.confidence > 0 && value.confidence <= 100);
    if (hasSearch) {
      assert.equal(value.origin, 'ocr');
      assert.equal(value.native_text_present, false);
      assert.equal(value.words_truncated, false);
      assert.ok(value.words.length);
      for (const word of value.words) {
        assert.ok(word.line > 0 && word.block > 0 && word.paragraph > 0);
        assert.ok(word.confidence >= 0 && word.confidence <= 100);
        const { x, y, width, height } = word.bounds;
        assert.ok(x >= 0 && y >= 0 && width > 0 && height > 0 && x + width <= 1 && y + height <= 1);
        assert.ok(word.citation.startsWith('#page=1&sha256=' + sha + '&rect='));
      }
      if (language === 'chi_sim+eng') {
        const marker = value.words.find(word => word.text === '2026');
        assert.ok(marker);
        assert.ok(Math.abs(marker.bounds.x * value.width - 1077) < 15);
        assert.ok(Math.abs(marker.bounds.y * value.height - 483) < 15);
      }
    }
  }
  const blank = parse(invoke('ocr', 2, { language: 'eng' }, null));
  assert.equal(blank.text, '');
  assert.equal(blank.confidence, null);
  if (hasSearch) assert.deepEqual(blank.words, []);
  assert.equal(invoke('ocr', 1, { language: 'eng' }, '0'.repeat(64)).isError, true);
  assert.equal(invoke('ocr', 3, { language: 'eng' }).isError, true);
  assert.deepEqual(readFileSync(path), bytes);
});

function nativeDocument(pages, signed = false) {
  const refs = Array.from({ length: pages }, (_, i) => (2 * i + 4) + ' 0 R');
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Count ' + pages + ' /Kids [' + refs.join(' ') + '] >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ];
  for (let page = 1; page <= pages; page++) {
    const value = page === 1 ? 'match '.repeat(30) : 'page ' + String(page).padStart(4, '0');
    const stream = 'BT /F 10 Tf 10 180 Td (' + value + ') Tj ET';
    objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1100 350] /Rotate ' + ((page % 4) * 90)
      + ' /Resources << /Font << /F 3 0 R >> >> /Contents ' + (page * 2 + 3) + ' 0 R >>',
      '<< /Length ' + stream.length + ' >>\nstream\n' + stream + '\nendstream');
  }
  if (signed) {
    objects[0] = '<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [' + (objects.length + 1) + ' 0 R] /SigFlags 3 >> >>';
    objects.push('<< /FT /Sig /V << /Type /Sig /Contents (fixture) /ByteRange [0 10 20 30] >> >>');
  }
  let pdf = '%PDF-1.5\n';
  let offsets = '0000000000 65535 f \n';
  objects.forEach((value, index) => {
    offsets += String(pdf.length).padStart(10, '0') + ' 00000 n \n';
    pdf += (index + 1) + ' 0 obj\n' + value + '\nendobj\n';
  });
  const size = objects.length + 1;
  return Buffer.from(pdf + 'xref\n0 ' + size + '\n' + offsets + 'trailer\n<< /Size ' + size
    + ' /Root 1 0 R >>\nstartxref\n' + pdf.length + '\n%%EOF\n');
}

test('native reads and verified edits cite their own revision and signed files stay read-only', {
  skip: !hasSearch || !process.env.ASH_TEST_PDF_WORKER,
}, t => {
  const hash = bytes => createHash('sha256').update(bytes).digest('hex');
  const invoke = (bytes, name, args, error) => {
    const dir = mkdtempSync(join(tmpdir(), 'ash-file-tool-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const path = join(dir, 'input');
    const output = join(dir, 'output');
    writeFileSync(path, bytes);
    const request = call(name, { ...args, path, page: 1 });
    request[1]._meta = { 'ash/file': { version: 1, output: name === 'read' ? null : output } };
    const { result } = runServer(process.env.ASH_TEST_PDF_WORKER, [request])[0];
    assert.deepEqual(readFileSync(path), bytes);
    if (error) {
      assert.equal(result.isError, true);
      assert.match(result.content[0].text, error);
      assert.equal(existsSync(output), false);
      return;
    }
    assert.ok(!result.isError, result.content[0].text.slice(0, 200));
    const value = JSON.parse(result.content[0].text);
    const saved = name === 'read' ? bytes : readFileSync(output);
    assert.equal(value.sha256, hash(saved));
    assert.equal(value.citation, '#page=1&sha256=' + hash(saved));
    assert.equal(value.page_count, 2);
    if (args.render) assert.equal(result.content[1].mimeType, 'image/png');
    return { saved, value };
  };
  const original = nativeDocument(2);
  const { value } = invoke(original, 'read', read);
  assert.equal(value.annotation_restriction, null);
  assert.equal(value.annotations.length, 0);
  invoke(original, 'annotate', annotate, /version changed/i);
  const edited = invoke(original, 'annotate', { ...annotate, expected_sha256: hash(original) });
  assert.notEqual(edited.value.sha256, value.sha256);
  assert.equal(edited.value.annotations[0].contents, note.contents);
  const reopened = invoke(edited.saved, 'read', { ...read, render: false });
  assert.equal(reopened.value.annotations[0].contents, note.contents);
  const signed = nativeDocument(2, true);
  assert.equal(invoke(signed, 'read', read).value.annotation_restriction, 'signed');
  invoke(signed, 'annotate', { ...annotate, expected_sha256: hash(signed) }, /signed/i);
});

test('native search reaches page 999 and resumes within a dense rotated page without leaking snapshot paths', {
  skip: !hasSearch || !process.env.ASH_TEST_PDF_WORKER,
}, t => {
  const dir = mkdtempSync(join(tmpdir(), 'ash-file-tool-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'input');
  const bytes = nativeDocument(1000);
  const sha = createHash('sha256').update(bytes).digest('hex');
  writeFileSync(path, bytes);
  const find = (query, options = {}, error = false) => {
    const request = call('search', { path, query, cursor: null, expected_sha256: null, match_case: false, whole_word: true, ...options });
    request[1]._meta = { 'ash/file': { version: 1, output: null } };
    const result = runServer(process.env.ASH_TEST_PDF_WORKER, [request])[0].result;
    assert.equal(!!result.isError, error, result.content[0].text.slice(0, 300));
    assert.ok(!result.content[0].text.includes('ash-file-tool-'));
    if (error) return;
    const value = JSON.parse(result.content[0].text);
    assert.equal(value.sha256, sha);
    assert.equal(value.page_count, 1000);
    assert.equal(value.saved_only, true);
    return value;
  };
  const unique = find('PAGE 0999');
  assert.equal(unique.next, null);
  assert.equal(unique.matches.length, 1);
  const [hit] = unique.matches;
  assert.equal(hit.page, 999);
  assert.deepEqual([hit.start, hit.end], [0, 9]);
  assert.ok(hit.bounds.length && !hit.bounds_truncated);
  assert.equal(hit.excerpt, 'page 0999');
  assert.ok(hit.citation.startsWith('#page=999&sha256=' + sha + '&rect='));
  assert.equal(find('PAGE 0999', { match_case: true }).matches.length, 0);
  const first = find('match');
  assert.equal(first.matches.length, 24);
  assert.equal(first.next.page, 1);
  const rest = find('match', { cursor: first.next, expected_sha256: sha });
  assert.equal(rest.matches.length, 6);
  assert.equal(rest.matches[0].start, first.next.offset);
  assert.equal(rest.next, null);
  for (const change of [{ cursor: first.next }, { cursor: { page: 1, offset: -1 } }, { expected_sha256: '0'.repeat(64) },
    { query: ' ' }, { query: 'x'.repeat(513) }, { edit: note }]) find('match', change, true);
  assert.deepEqual(readFileSync(path), bytes);
});
