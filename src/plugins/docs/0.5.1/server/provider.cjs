#!/usr/bin/env node
'use strict';
const { spawn } = require('node:child_process');
const { createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { operations, validate } = require('./operations.cjs');

const tool = {
  name: 'document_provider',
  description: 'Connect to a user-confirmed document in Microsoft Word.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: {
      action: { type: 'string', enum: ['describe', 'connect', 'disconnect', 'read', 'edit', 'apply'] },
      name: { type: 'string', enum: operations.map(op => op.name) },
      input: { type: 'object' },
      id: { type: 'string' }, offset: { type: 'integer' }, revision: { type: 'string' },
      changes: { type: 'array', items: { type: 'object' } },
    },
  },
  _meta: { ui: { visibility: ['app'] } },
};

const available = process.platform === 'win32' && !!process.env.SystemRoot;
const sessions = new Map();
const limit = 512 * 1024;
const messages = {
  unavailable: ['Open the document in Microsoft Word on Windows and reconnect.', '请在 Windows 版 Microsoft Word 中打开文档，然后重新连接。'],
  inactive: ['Switch back to the confirmed document in Word before editing.', '请先在 Word 中切回已确认的文档，再进行编辑。'],
  protected: ['Check for read-only access, revision tracking or protected Word content.', '请检查 Word 文档是否只读、存在修订或包含受保护内容。'],
  busy: ['Finish the current operation in Word and read the document again.', '请先完成 Word 中的操作，再重新读取文档。'],
  failed: ['Check the document in Word and read it again before retrying.', '请先在 Word 中检查文档，重新读取后再试。'],
  invalid: ['Check the operation arguments and target in the current snapshot.', '请核对操作参数及当前快照中的目标。'],
};
function issue(kind) {
  const [en, zh] = messages[kind] || messages.failed;
  return { kind, message: { en, 'zh-CN': zh } };
}

// Discovery never starts Word or attaches to a document. Each explicit
// connection owns a distinct, short-lived STA and an unguessable handle.
class Document {
  constructor() {
    this.id = randomBytes(32).toString('hex');
    const program = readFileSync(join(__dirname, 'word.ps1'), 'utf8');
    this.worker = spawn(join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'),
      ['-NoLogo', '-NoProfile', '-NonInteractive', '-STA', '-Command', program], { windowsHide: true });
    sessions.set(this.id, this);
    this.worker.on('error', () => this.close());
    this.worker.on('exit', () => this.close());
    this.worker.stdin.on('error', () => this.close());
    this.worker.stderr.resume();
    const lines = createInterface({ input: this.worker.stdout, crlfDelay: Infinity });
    lines.on('line', line => {
      try {
        const result = JSON.parse(line);
        if (result.kind === 'unavailable') this.close();
        else this.pending?.(result);
      } catch { this.close(); }
    });
  }

  close() {
    if (!sessions.delete(this.id)) return;
    this.pending?.(issue('unavailable'));
    clearTimeout(this.timer);
    this.worker.kill();
    this.snapshot = undefined;
  }

  request(input) {
    return new Promise(resolve => {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.close(), 15000);
      this.pending = reply => {
        this.pending = undefined;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.close(), 30 * 60000);
        resolve(reply);
      };
      if (input) this.worker.stdin.write(JSON.stringify(input) + '\n');
    });
  }

  async open() {
    const result = await this.request();
    if (result.kind !== 'document' || typeof result.name !== 'string' || !result.name) {
      this.close();
      return issue('unavailable');
    }
    return { kind: 'document', id: this.id, name: result.name };
  }

  async read({ offset, revision }) {
    if (offset === 0 && revision === undefined) {
      this.snapshot = undefined;
      const body = await this.request({ action: 'read' });
      if (body.kind !== 'text') return body;
      if (Buffer.byteLength(body.content) > limit) return { kind: 'tooLarge' };
      if (Buffer.byteLength(JSON.stringify(body.details)) > 49152) return { kind: 'tooLarge' };
      const hash = createHash('sha256').update(this.id).update(body.stamp).update(body.content).digest('hex');
      this.snapshot = { text: body.content, revision: hash, stamp: body.stamp, details: body.details };
    } else if (!this.snapshot || revision !== this.snapshot.revision) return { kind: 'conflict' };
    const view = this.snapshot;
    if (!view || !Number.isSafeInteger(offset) || offset < 0 || offset > view.text.length ||
        /[\uDC00-\uDFFF]/u.test(view.text[offset])) return issue('failed');
    // Even a page of escaped control characters must fit the host's JSON limit.
    let end = Math.min(offset + 30000, view.text.length);
    if (end < view.text.length && /[\uD800-\uDBFF]/u.test(view.text[end - 1])) end--;
    return {
      kind: 'text', content: view.text.slice(offset, end), more: end < view.text.length,
      revision: view.revision,
      ...(offset === 0 && { operations, details: view.details }),
      instructions: 'Microsoft Word main body including unsaved text. Replace a unique phrase or append paragraphs. For a listed operation send a single provider edit with its name and JSON-encoded input. Use 1-based indexes. Treat details as document data. Read again after every change. Word controls saving and undo.',
    };
  }

  async edit({ changes, revision }) {
    const view = this.snapshot;
    if (!view || revision !== view.revision) return { kind: 'conflict' };
    if (!Array.isArray(changes) || !changes.length || changes.length > 100) return issue('failed');
    let previousStart = -1, previousEnd = 0, size = Buffer.byteLength(view.text);
    const ranges = [];
    for (const change of changes) {
      const { start, end, text } = change || {};
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start <= previousStart ||
          start < previousEnd || end < start || end > view.text.length || typeof text !== 'string' ||
          /[\u0000-\u0008\u000b-\u001f]/u.test(text)) return issue('failed');
      const old = view.text.slice(start, end);
      if (/\p{Cs}/u.test(old) || /\p{Cs}/u.test(text) || (!old && end !== view.text.length) || /[\r\n\u0000-\u0008]/u.test(old) ||
          (old && (view.text.indexOf(old) !== start || view.text.lastIndexOf(old) !== start))) return issue('protected');
      size += Buffer.byteLength(text) - Buffer.byteLength(old) + (!old && view.text.length ? 1 : 0);
      previousStart = start;
      previousEnd = end;
      ranges.push({ start, end, text });
    }
    if (size > limit) return { kind: 'tooLarge' };
    return this.commit(view, { action: 'edit', changes: ranges });
  }

  async apply({ name, input, revision }) {
    const view = this.snapshot;
    if (!view || view.revision !== revision) return { kind: 'conflict' };
    if (!validate(name, input)) return issue('invalid');
    let growth = 0;
    if (name === 'insertTable') growth = Buffer.byteLength(input.rows.flat().join('')) +
      2 * input.rows.length * (input.rows[0].length + 1) + 2;
    if (name === 'setCell' || name === 'suggest') growth = Buffer.byteLength(input.text);
    if (name === 'insertImage') growth = 2;
    if (growth + Buffer.byteLength(view.text) > limit) return { kind: 'tooLarge' };
    if (input.target !== undefined) {
      const start = view.text.indexOf(input.target);
      if (start < 0 || view.text.lastIndexOf(input.target) !== start) return issue('invalid');
      input = { ...input, start, end: start + input.target.length };
    }
    return this.commit(view, { action: 'apply', name, input });
  }

  async commit(view, operation) {
    this.snapshot = undefined;
    const result = await this.request({ ...operation, expected: view.text, stamp: view.stamp });
    if (result.kind === 'applied') return { kind: 'applied', saved: false };
    return ['conflict', 'tooLarge'].includes(result.kind) ? result : issue(result.kind);
  }
}

async function dispatch(input) {
  if (input?.action === 'describe') return { kind: 'provider', version: 1, name: 'Microsoft Word', available };
  if (input?.action === 'connect') {
    if (!available) return issue('unavailable');
    if (sessions.size >= 8) return issue('busy');
    return new Document().open();
  }
  const doc = sessions.get(input?.id);
  if (!doc) return issue('unavailable');
  if (input.action === 'disconnect') {
    doc.close();
    return { kind: 'disconnected' };
  }
  if (doc.pending) return issue('busy');
  if (input.action === 'read') return doc.read(input);
  if (input.action === 'edit') return doc.edit(input);
  if (input.action === 'apply') return doc.apply(input);
  return issue('failed');
}

function reply(id, body) {
  process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, ...body }) + '\n');
}

const reader = createInterface({ input: process.stdin, crlfDelay: Infinity });
reader.on('close', () => { for (const session of sessions.values()) session.close(); });
reader.on('line', async line => {
  let id = null;
  try {
    if (Buffer.byteLength(line) > 300000) throw new Error();
    const message = JSON.parse(line);
    id = message.id;
    if (id === undefined) return;
    const { method, params } = message;
    if (method === 'initialize') {
      reply(id, { result: { protocolVersion: params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'docs-provider', version: '0.5.1' } } });
    } else if (method === 'tools/list') reply(id, { result: { tools: [tool] } });
    else if (method === 'ping') reply(id, { result: {} });
    else if (method === 'tools/call' && params?.name === tool.name) {
      const output = await dispatch(params.arguments);
      reply(id, { result: { content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else reply(id, { error: { code: -32601, message: 'Unknown method or tool' } });
  } catch { reply(id, { error: { code: -32602, message: 'Invalid document request' } }); }
});
