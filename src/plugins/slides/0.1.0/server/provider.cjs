#!/usr/bin/env node
'use strict';
const { spawn } = require('node:child_process');
const { createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { operations, instructions, validate } = require('./operations.cjs');
const { displayName } = require('../connectors/powerpoint-app.json');
const program = readFileSync(join(__dirname, 'powerpoint.ps1'), 'utf8');
const serverInfo = { name: 'slides-provider', version: '0.1.0' };

const available = process.platform === 'win32' && !!process.env.SystemRoot;
const sessions = new Map();
const tool = {
  name: 'document_provider',
  description: 'Connect to a user-confirmed document in ' + displayName + '.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: {
      action: { type: 'string', enum: ['describe', 'connect', 'disconnect', 'read', 'apply'] },
      id: { type: 'string' }, offset: { type: 'integer', minimum: 0 }, revision: { type: 'string' },
      name: { type: 'string', enum: operations.map(op => op.name) }, input: { type: 'object' },
    },
  },
  _meta: { ui: { visibility: ['app'] } },
};

const messages = {
  unavailable: ['Open the document in ' + displayName + ' on Windows and reconnect.', '请在 Windows 版 ' + displayName + ' 中打开文档，然后重新连接。'],
  inactive: ['Switch back to the confirmed document in ' + displayName + '.', '请在 ' + displayName + ' 中切回已确认的文档。'],
  protected: ['Check for read-only or protected content in ' + displayName + '.', '请检查 ' + displayName + ' 中的内容是否只读或受保护。'],
  busy: ['Finish the current operation and read again.', '请先完成当前操作，再重新读取。'],
  invalid: ['Check the operation and its target in the latest snapshot.', '请核对操作参数及最新快照中的目标。'],
  failed: ['Check the result in ' + displayName + ' and read again before retrying.', '请先在 ' + displayName + ' 中检查结果，重新读取后再试。'],
};
function issue(kind) {
  if (kind === 'conflict' || kind === 'tooLarge') return { kind };
  if (!Object.hasOwn(messages, kind)) kind = 'failed';
  const [en, zh] = messages[kind];
  return { kind, message: { en, 'zh-CN': zh } };
}

// One STA owns the confirmed COM object for its entire lifetime. Discovery
// and file tools never attach to a running application.
class Document {
  constructor() {
    this.id = randomBytes(32).toString('hex');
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
        if (!this.pending || result.kind === 'unavailable') this.close();
        else this.pending(result);
      } catch { this.close(); }
    });
  }

  close() {
    if (!sessions.delete(this.id)) return;
    this.pending?.(issue('unavailable'));
    clearTimeout(this.timer);
    this.snapshot = undefined;
    // EOF lets PowerShell release COM references before the process exits.
    // Keep a deadline for an unresponsive application.
    if (this.worker.exitCode === null && this.worker.signalCode === null) {
      this.worker.stdin.end();
      const deadline = setTimeout(() => this.worker.kill(), 2000);
      this.worker.once('exit', () => clearTimeout(deadline));
      deadline.unref();
    }
  }

  request(input) {
    return new Promise(resolve => {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.close(), 15000);
      this.pending = result => {
        this.pending = undefined;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.close(), 30 * 60000);
        resolve(result);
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
    if (!Number.isSafeInteger(offset) || offset < 0) return issue('invalid');
    if (offset === 0 && revision === undefined) {
      this.snapshot = undefined;
      const body = await this.request({ action: 'read' });
      if (body.kind !== 'text') return issue(body.kind);
      const { content, details, stamp } = body;
      if (typeof content !== 'string' || typeof stamp !== 'string' || !stamp || !details) return issue('failed');
      if (Buffer.byteLength(content) > 524288 || Buffer.byteLength(JSON.stringify(details)) > 49152) return issue('tooLarge');
      const hash = createHash('sha256').update(this.id).update(JSON.stringify([stamp, content])).digest('hex');
      this.snapshot = { content, details, stamp, revision: hash };
    } else if (!this.snapshot || revision !== this.snapshot.revision) return issue('conflict');
    const view = this.snapshot;
    if (offset > view.content.length || /[\uDC00-\uDFFF]/u.test(view.content[offset])) return issue('invalid');
    // Offsets count UTF-16 code units. Keep both halves of a surrogate pair on the same page.
    let end = Math.min(offset + 30000, view.content.length);
    if (end < view.content.length && /[\uD800-\uDBFF]/u.test(view.content[end - 1])) end--;
    return {
      kind: 'text', content: view.content.slice(offset, end), more: end < view.content.length,
      revision: view.revision, instructions, ...(offset === 0 && { operations, details: view.details }),
    };
  }

  async apply({ name, input, revision }) {
    const view = this.snapshot;
    if (!view || view.revision !== revision) return issue('conflict');
    if (!input || typeof input !== 'object' || Array.isArray(input) || !operations.some(op => op.name === name)
        || Buffer.byteLength(JSON.stringify(input)) > 131072 || !validate(name, input)) return issue('invalid');
    // The worker rechecks both content and structure immediately before modifying the document.
    this.snapshot = undefined;
    const result = await this.request({ action: 'apply', name, input, expected: view.content, stamp: view.stamp });
    return result.kind === 'applied' ? { kind: 'applied', saved: false } : issue(result.kind);
  }
}

async function dispatch(input) {
  if (input?.action === 'describe') return { kind: 'provider', version: 1, name: displayName, available };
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
  if (input.action === 'apply') return doc.apply(input);
  return issue('invalid');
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
      reply(id, { result: { protocolVersion: params.protocolVersion, capabilities: { tools: {} }, serverInfo } });
    } else if (method === 'tools/list') reply(id, { result: { tools: [tool] } });
    else if (method === 'ping') reply(id, { result: {} });
    else if (method === 'tools/call' && params?.name === tool.name) {
      const output = await dispatch(params.arguments);
      reply(id, { result: { content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else reply(id, { error: { code: -32601, message: 'Unknown method or tool' } });
  } catch { reply(id, { error: { code: -32602, message: 'Invalid document request' } }); }
});
