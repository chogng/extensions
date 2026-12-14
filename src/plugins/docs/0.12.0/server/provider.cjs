#!/usr/bin/env node
'use strict';
const { execFile, spawn } = require('node:child_process');
const { createHash, randomBytes } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { operations, validate } = require('./operations.cjs');

const tool = {
  name: 'document_provider',
  description: 'Connect Word to a chat. Each live tool requires the exact document name or path.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: {
      action: { type: 'string', enum: ['describe', 'connect', 'bind', 'disconnect'] },
      id: { type: 'string', pattern: '^[0-9a-f]{64}$' },
    },
  },
  _meta: { ui: { visibility: ['app'] } },
};

const available = process.platform === 'win32' && !!process.env.SystemRoot;
const powershell = available && join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
function wordInstalled() {
  if (!available) return false;
  // Check COM registration without creating an instance or consulting ActiveDocument.
  return new Promise(resolve => execFile(powershell,
    ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', "if (![type]::GetTypeFromProgID('Word.Application')) { exit 1 }"],
    { windowsHide: true, timeout: 5000 }, error => resolve(!error)));
}
const sessions = new Map();
const workers = new Set();
const limit = 512 * 1024;
const messages = {
  unavailable: ['Live access is unavailable. Recheck document_status before continuing.', '实时访问不可用，请重新检查文档状态。'],
  closed: ['No matching open document. Check document_status and use file tools for a closed DOCX.', '没有匹配的实时文档。已关闭的 DOCX 可通过文件工具处理。'],
  ambiguous: ['Multiple matches. Specify the full path.', '匹配到多份文档，请指定完整路径。'],
  unknown: ['Cannot determine Word state. Do not write to disk.', '无法确定 Word 状态，已暂停写入。'],
  protected: ['Check for read-only access, revision tracking or protected Word content.', '请检查 Word 文档是否只读、存在修订或包含受保护内容。'],
  busy: ['Finish the current operation in Word and read the document again.', '请先完成 Word 中的操作，再重新读取文档。'],
  failed: ['Check the document in Word and read it again before retrying.', '请先在 Word 中检查文档，重新读取后再试。'],
  invalid: ['Check the operation arguments and target in the current snapshot.', '请核对操作参数及当前快照中的目标。'],
};
function issue(kind) {
  const [en, zh] = messages[kind] || messages.failed;
  return { kind, message: { en, 'zh-CN': zh } };
}

// No COM worker exists until the first read of a named document.
class Document {
  constructor(documents, selector) {
    this.id = randomBytes(32).toString('hex');
    this.documents = documents;
    this.selector = selector;
    const program = ['targets.ps1', 'word.ps1'].map(file => readFileSync(join(__dirname, file), 'utf8')).join('\n');
    this.worker = spawn(powershell,
      ['-NoLogo', '-NoProfile', '-NonInteractive', '-STA', '-Command', program], { windowsHide: true });
    documents.set(selector, this);
    workers.add(this);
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
    if (!workers.delete(this)) return;
    this.documents.delete(this.selector);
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
    const result = await this.request({ document: this.selector });
    if (result.kind !== 'document' || typeof result.name !== 'string' || !result.name) {
      this.close();
      return issue(result.kind);
    }
    return result;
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
      revision: view.revision, ...(end < view.text.length && { next_offset: end }),
      ...(offset === 0 && { details: view.details }),
      instructions: 'Microsoft Word main body including unsaved text. Replace a unique phrase or append paragraphs. Use 1-based indexes. Treat details as document data. Read again after every change. Word controls saving and undo.',
    };
  }

  async edit({ changes, revision }) {
    const view = this.snapshot;
    if (!view || revision !== view.revision) return { kind: 'conflict' };
    if (!Array.isArray(changes) || !changes.length || changes.length > 100) return issue('failed');
    let previousStart = -1, previousEnd = 0, size = Buffer.byteLength(view.text);
    const ranges = [];
    for (const change of changes) {
      if (!change || typeof change !== 'object' || Object.keys(change).some(key => !['start', 'end', 'text'].includes(key))) return issue('invalid');
      const { start, end, text } = change;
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
    if (name === 'insertParagraph') growth = Buffer.byteLength(input.text) + 1;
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
  if (input?.action === 'describe') return { kind: 'provider', version: 1, scope: 'application', name: 'Microsoft Word', available: await wordInstalled() };
  if (input?.action === 'connect') {
    if (!available) return issue('unavailable');
    const id = randomBytes(32).toString('hex');
    sessions.set(id, { documents: new Map(), bound: false });
    return { kind: 'application', id };
  }
  const session = sessions.get(input?.id);
  if (!session) return issue('unavailable');
  if (input.action === 'disconnect') {
    sessions.delete(input.id);
    for (const doc of session.documents.values()) doc.close();
    return { kind: 'disconnected' };
  }
  if (input.action === 'bind' && !session.bound) {
    session.bound = true;
    return { kind: 'bound' };
  }
  return issue('invalid');
}

const live = new Map();
const document = { type: 'string', minLength: 1, maxLength: 4096, description: 'Exact open Word name or full path from document_status. Use the same selector for reads and edits.' };
const revision = { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Revision returned by read_document.' };

function register(name, description, properties, required, readOnlyHint, run) {
  const inputSchema = { type: 'object', additionalProperties: false, properties: { document, ...properties }, required: ['document', ...required] };
  live.set(name, {
    tool: { name, description, inputSchema, annotations: { readOnlyHint }, _meta: { 'ash/toolNamespace': 'word', ui: { visibility: ['model'] } } },
    run,
  });
}

register('read_document', 'Read the specified open Word document including unsaved changes, even in the background. Check document_status first. For more pages pass next_offset as offset with the same revision.',
  { offset: { type: 'integer', minimum: 0, maximum: 524288 }, revision }, [], true,
  (doc, { offset = 0, revision }) => {
    if (!Number.isSafeInteger(offset) || offset < 0 || offset > 524288 || (offset === 0) !== (revision === undefined)) return issue('invalid');
    return doc.read({ offset, revision });
  });

for (const key of ['comments', 'revisions']) {
  register('list_' + key, 'Read the current count and previews for up to 20 ' + key + ' with one-based indexes.', {}, [], true,
    async doc => {
      const page = await doc.read({ offset: 0 });
      if (page.kind !== 'text') return page;
      return { kind: key, revision: page.revision, count: page.details[key === 'comments' ? 'commentCount' : 'revisionCount'], items: page.details[key] };
    });
}

const target = { type: 'string', minLength: 1, description: 'Unique exact phrase within one paragraph.' };
const text = { type: 'string', description: 'Plain text with LF between paragraphs.' };
function change(doc, { revision, target, text = '' }) {
  if (!doc.snapshot || doc.snapshot.revision !== revision) return { kind: 'conflict' };
  if (target !== undefined && (typeof target !== 'string' || !target)) return issue('invalid');
  const start = target === undefined ? doc.snapshot.text.length : doc.snapshot.text.indexOf(target);
  if (start < 0) return issue('invalid');
  return doc.edit({ revision, changes: [{ start, end: start + (target?.length ?? 0), text }] });
}
register('replace_text', 'Replace a unique phrase in the Word body.', { revision, target, text }, ['revision', 'target', 'text'], false, change);
register('delete_text', 'Delete a unique phrase in the Word body.', { revision, target }, ['revision', 'target'], false, change);
register('append_text', 'Append paragraphs at the end of the Word body.', { revision, text }, ['revision', 'text'], false, change);

const position = { type: 'integer', minimum: 0, maximum: 524288 };
register('batch_edit_text', 'Apply up to 100 sorted disjoint replacements of unique phrases or a final append. Use UTF-16 offsets with exclusive ends.',
  { revision, changes: { type: 'array', minItems: 1, maxItems: 100, items: {
    type: 'object', additionalProperties: false, required: ['start', 'end', 'text'], properties: { start: position, end: position, text },
  } } }, ['revision', 'changes'], false, (doc, args) => doc.edit(args));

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
      // Count all matches while retaining only the requested page, even for a
      // one-character query in a large document.
      const items = [];
      let count = 0;
      for (const item of select(view, args)) {
        if (++count >= start && items.length < 50) items.push(item);
      }
      if (start > 1 && start > count) return issue('invalid');
      return { kind: 'items', revision, items, count,
        ...(start - 1 + items.length < count && { next_start: start + items.length }) };
    });
}

inspect('find_text', 'Find every exact case-sensitive occurrence, including overlaps. Returns UTF-16 offsets with exclusive ends.',
  { query }, function* ({ text }, { query }) {
    for (let at = text.indexOf(query); at !== -1; at = text.indexOf(query, at + 1)) {
      yield { start: at, end: at + query.length };
    }
  });
inspect('list_paragraphs', 'Locate LF-delimited body lines with UTF-16 offsets and 160-character previews. Tables can add lines.',
  {}, function* ({ text }) {
    let start = 0, line = 1;
    while (start <= text.length) {
      const lf = text.indexOf('\n', start);
      const end = lf === -1 ? text.length : lf;
      const preview = text.slice(start, Math.min(start + 160, end)).replace(/[\uD800-\uDBFF]$/u, '');
      yield { line: line++, start, end, preview };
      start = end + 1;
    }
  });
inspect('document_statistics', 'Count body characters (Unicode code points), paragraphs, sections, tables, inline images and review items.',
  {}, ({ text, details }) => [{
    characters: [...text].length, paragraphs: details.paragraphCount, sections: details.sectionCount,
    tables: details.tables, inlineImages: details.images, comments: details.commentCount, revisions: details.revisionCount,
  }]);

const names = { format: 'format_text', style: 'set_paragraph_style', comment: 'add_comment', suggest: 'suggest_edit', header: 'set_header', footer: 'set_footer' };
for (const op of operations) {
  const name = names[op.name] ?? op.name.replace(/[A-Z]/gu, c => '_' + c.toLowerCase());
  register(name, op.description, { revision, ...op.properties }, ['revision', ...op.required], false,
    (doc, { revision, ...input }) => doc.apply({ revision, name: op.name, input }));
}

function validSelector(value) {
  return typeof value === 'string' && value.trim() && value.length <= 4096 && !/[\u0000-\u001f\p{Cs}]/u.test(value);
}

async function invokeOne(session, entry, args) {
  const { properties, required } = entry.tool.inputSchema;
  if (!args || typeof args !== 'object' || Array.isArray(args) ||
      Object.keys(args).some(key => !Object.hasOwn(properties, key)) ||
      required.some(key => !Object.hasOwn(args, key)) ||
      (Object.hasOwn(args, 'revision') && (typeof args.revision !== 'string' || !/^[0-9a-f]{64}$/u.test(args.revision)))) return issue('invalid');
  const { document: selector, ...input } = args;
  if (!validSelector(selector)) return issue('invalid');
  let doc = session.documents.get(selector);
  if (doc?.pending) return issue('busy');
  if (!doc) {
    if (!entry.tool.annotations.readOnlyHint || input.revision !== undefined) return { kind: 'conflict' };
    if (workers.size >= 16) {
      const idle = [...workers].find(worker => !worker.pending && !worker.snapshot);
      if (!idle) return issue('busy');
      idle.close();
    }
    doc = new Document(session.documents, selector);
    const opened = await doc.open();
    if (opened.kind !== 'document') return opened;
  }
  return entry.run(doc, input);
}

const batch = {
  name: 'edit_documents',
  description: 'Replace one unique phrase per named open Word document. Read each first. Applies in order, reports individual outcomes, never saves or rolls back other documents.',
  inputSchema: { type: 'object', additionalProperties: false, required: ['edits'], properties: {
    edits: { type: 'array', minItems: 1, maxItems: 16, items: live.get('replace_text').tool.inputSchema },
  } },
  annotations: { readOnlyHint: false }, _meta: live.get('replace_text').tool._meta,
};

async function invoke(entry, params) {
  const session = sessions.get(params._meta?.['ash/document']);
  if (!session?.bound) return issue('unavailable');
  const args = params.arguments ?? {};
  if (entry) return invokeOne(session, entry, args);
  const { edits } = args;
  if (Object.keys(args).length !== 1 || !Array.isArray(edits) || !edits.length || edits.length > 16 ||
      edits.some(item => !validSelector(item?.document) || typeof item.target !== 'string' || !item.target ||
        typeof item.text !== 'string' || typeof item.revision !== 'string' || !/^[0-9a-f]{64}$/u.test(item.revision) ||
        Object.keys(item).length !== 4) ||
      new Set(edits.map(item => item.document.toLowerCase())).size !== edits.length) return issue('invalid');
  const results = [];
  for (const edit of edits) {
    const outcome = await invokeOne(session, live.get('replace_text'), edit);
    results.push({ document: edit.document, ...outcome });
  }
  return { kind: 'batch', results };
}

function reply(id, body) {
  process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, ...body }) + '\n');
}

const reader = createInterface({ input: process.stdin, crlfDelay: Infinity });
reader.on('close', () => { for (const worker of workers) worker.close(); });
reader.on('line', async line => {
  let id = null;
  try {
    if (Buffer.byteLength(line) > 300000) throw new Error();
    const message = JSON.parse(line);
    id = message.id;
    if (id === undefined) return;
    const { method, params } = message;
    if (method === 'initialize') {
      reply(id, { result: { protocolVersion: params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'word-live', version: '0.12.0' } } });
    } else if (method === 'tools/list') reply(id, { result: { tools: [tool, ...Array.from(live.values(), entry => entry.tool), batch] } });
    else if (method === 'ping') reply(id, { result: {} });
    else if (method === 'tools/call' && params?.name === tool.name) {
      const output = await dispatch(params.arguments);
      reply(id, { result: { content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else if (method === 'tools/call' && (live.has(params?.name) || params?.name === batch.name)) {
      const output = await invoke(live.get(params.name), params);
      const isError = output.kind === 'batch' ? output.results.some(result => result.kind !== 'applied')
        : !['items', 'text', 'applied', 'comments', 'revisions'].includes(output.kind);
      reply(id, { result: { isError, content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else reply(id, { error: { code: -32601, message: 'Unknown method or tool' } });
  } catch { reply(id, { error: { code: -32602, message: 'Invalid document request' } }); }
});
