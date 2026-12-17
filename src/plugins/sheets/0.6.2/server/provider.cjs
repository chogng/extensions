#!/usr/bin/env node
'use strict';
const { spawn } = require('node:child_process');
const { createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { operations, instructions, validate } = require('./operations.cjs');
const displayName = require('../plugin.json').servers?.['excel-live'].connector.name
  ?? require('../connectors/document-provider.json').displayName;
const program = readFileSync(join(__dirname, 'excel.ps1'), 'utf8');
const serverInfo = { name: 'excel-live', version: '0.6.2' };

const available = process.platform === 'win32' && !!process.env.SystemRoot;
const sessions = new Map();
const tool = {
  name: 'document_provider',
  description: 'Connect to a user-confirmed document in ' + displayName + '.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: {
      action: { type: 'string', enum: ['describe', 'connect', 'bind', 'disconnect'] },
      id: { type: 'string', pattern: '^[0-9a-f]{64}$' },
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
      revision: view.revision, ...(end < view.content.length && { next_offset: end }), instructions, ...(offset === 0 && { details: view.details }),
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
  if (input.action === 'bind' && !doc.bound && !doc.pending) {
    doc.bound = true;
    return { kind: 'bound' };
  }
  return issue('invalid');
}

const live = new Map();
const revision = { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Revision returned by read_range.' };

function register(name, description, properties, required, readOnlyHint, run) {
  const inputSchema = { type: 'object', additionalProperties: false, properties, required };
  live.set(name, {
    tool: { name, description, inputSchema, annotations: { readOnlyHint }, _meta: { 'ash/toolNamespace': 'excel', ui: { visibility: ['model'] } } },
    run,
  });
}

register('read_range', 'Read the confirmed Excel range snapshot, including unsaved changes. For more pages pass next_offset as offset with the same revision.',
  { offset: { type: 'integer', minimum: 0, maximum: 524288 }, revision }, [], true,
  (doc, { offset = 0, revision }) => {
    if (!Number.isSafeInteger(offset) || offset < 0 || offset > 524288 || (offset === 0) !== (revision === undefined)) return issue('invalid');
    return doc.read({ offset, revision });
  });

const query = { type: 'string', minLength: 1, maxLength: 256 };
const start = { type: 'integer', minimum: 1, maximum: 524289, default: 1 };

function inspect(name, description, fields, select) {
  register(name, description + ' Uses the cached revision. Continue with next_start as start.',
    { revision, ...fields, start }, ['revision', ...Object.keys(fields)], true,
    (doc, { revision, start = 1, ...args }) => {
      const view = doc.snapshot;
      if (!view || view.revision !== revision) return issue('conflict');
      if (!Number.isInteger(start) || start < 1 || start > 524289 ||
          ('query' in args && (typeof args.query !== 'string' || !args.query.length ||
            args.query.length > 256 || /\p{Cs}/u.test(args.query)))) return issue('invalid');
      const items = select(view, args);
      if (!items || (start > 1 && start > items.length)) return issue('invalid');
      const page = items.slice(start - 1, start + 49);
      return { kind: 'items', revision, items: page, count: items.length,
        ...(start - 1 + page.length < items.length && { next_start: start + page.length }) };
    });
}

function cells(view) {
  return JSON.parse(view.content).cells;
}
inspect('find_cells', 'Find case-sensitive substrings in raw values or formulas in the current view. Returns matching addresses.',
  { query }, (view, { query }) => cells(view)
    .filter(cell => String(cell.value ?? '').includes(query) || cell.formula?.includes(query))
    .map(({ address }) => ({ address })));
inspect('list_formulas', 'Locate formulas in this view, with the first 256 UTF-16 units of each expression.',
  {}, view => cells(view).filter(cell => cell.formula).map(({ address, formula }) =>
    ({ address, preview: formula.slice(0, 256).replace(/[\uD800-\uDBFF]$/u, '') })));
inspect('find_duplicates', 'Group repeated nonempty raw values by type and exact value. Returns the cell addresses in each group.',
  {}, view => {
    const groups = new Map();
    for (const { address, value } of cells(view)) {
      if (value == null || value === '') continue;
      if (!groups.has(value)) groups.set(value, []);
      groups.get(value).push(address);
    }
    return [...groups.values()].filter(group => group.length > 1).map(addresses => ({ addresses }));
  });
inspect('summarize_range', 'Summarize the full view by column, including date serials. Numeric aggregates omit text and booleans. Overflow returns null.',
  {}, view => {
    const columns = new Map();
    for (const { address, formula, value } of cells(view)) {
      const column = address.match(/^[A-Z]+/u)[0];
      if (!columns.has(column)) columns.set(column, { column, nonempty: 0, formulas: 0, numbers: 0, sum: 0 });
      const stats = columns.get(column);
      stats.nonempty++;
      if (formula) stats.formulas++;
      if (!Number.isFinite(value)) continue;
      stats.numbers++;
      stats.sum += value;
      stats.min = Math.min(stats.min ?? value, value);
      stats.max = Math.max(stats.max ?? value, value);
      stats.average = stats.sum / stats.numbers;
    }
    return [...columns.values()];
  });

const names = { format: 'format_range' };
for (const op of operations) {
  const name = names[op.name] ?? op.name.replace(/[A-Z]/gu, c => '_' + c.toLowerCase());
  register(name, op.description, { revision, ...op.properties }, ['revision', ...op.required], false,
    (doc, { revision, ...input }) => doc.apply({ revision, name: op.name, input }));
}

function invoke(entry, params) {
  // The host supplies the confirmed handle outside the model's argument object.
  const doc = sessions.get(params._meta?.['ash/document']);
  if (!doc?.bound) return issue('unavailable');
  if (doc.pending) return issue('busy');
  const args = params.arguments ?? {};
  const { properties, required } = entry.tool.inputSchema;
  if (!args || typeof args !== 'object' || Array.isArray(args) ||
      Object.keys(args).some(key => !Object.hasOwn(properties, key)) ||
      required.some(key => !Object.hasOwn(args, key)) ||
      (Object.hasOwn(args, 'revision') && (typeof args.revision !== 'string' || !/^[0-9a-f]{64}$/u.test(args.revision)))) return issue('invalid');
  return entry.run(doc, args);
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
    } else if (method === 'tools/list') reply(id, { result: { tools: [tool, ...Array.from(live.values(), entry => entry.tool)] } });
    else if (method === 'ping') reply(id, { result: {} });
    else if (method === 'tools/call' && params?.name === tool.name) {
      const output = await dispatch(params.arguments);
      reply(id, { result: { content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else if (method === 'tools/call' && live.has(params?.name)) {
      const output = await invoke(live.get(params.name), params);
      const isError = !['items', 'text', 'applied', 'comments', 'revisions'].includes(output.kind);
      reply(id, { result: { isError, content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else reply(id, { error: { code: -32601, message: 'Unknown method or tool' } });
  } catch { reply(id, { error: { code: -32602, message: 'Invalid document request' } }); }
});
