'use strict';
const { createHash, randomBytes } = require('node:crypto');
const { validate } = require('./operations.cjs');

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

function validSelector(value) {
  return typeof value === 'string' && value.trim() && value.length <= 4096 && !/[\u0000-\u001f\p{Cs}]/u.test(value);
}

// A chat owns its own document references and snapshots. Only an explicit
// bind can enable calls. A closed session cannot be rebound.
class WordLiveSession {
  #state = 'pending';
  #documents = new Map();
  #adapter;
  #tools;

  constructor(adapter, tools) {
    this.#adapter = adapter;
    this.#tools = tools;
  }

  bind() {
    if (this.#state !== 'pending') return issue('invalid');
    this.#state = 'bound';
    return { kind: 'bound' };
  }

  close() {
    this.#state = 'closed';
    for (const doc of this.#documents.values()) doc.close();
    this.#documents.clear();
  }

  #acquire(key) {
    const doc = new WordDocument();
    const connection = this.#adapter.open({
      canRetire: () => !doc.busy && !doc.snapshot,
      onClose: () => {
        doc.snapshot = undefined;
        if (this.#documents.get(key) === doc) this.#documents.delete(key);
      },
    });
    if (!connection) return undefined;
    doc.connection = connection;
    this.#documents.set(key, doc);
    return doc;
  }

  async #status(args) {
    const { documents } = args;
    if (Object.keys(args).length !== 1 || !Array.isArray(documents) || !documents.length ||
        documents.length > 32 || !documents.every(validSelector)) return issue('invalid');
    const probe = this.#acquire(Symbol('status'));
    if (!probe) return issue('busy');
    try {
      const result = await probe.connection.request({ documents });
      return result.kind === 'unavailable' ? issue('unavailable') : result;
    } finally { probe.close(); }
  }

  async #one(entry, args) {
    if (this.#state !== 'bound') return issue('unavailable');
    if (!entry) return issue('invalid');
    const { properties, required } = entry.tool.inputSchema;
    if (Object.keys(args).some(key => !Object.hasOwn(properties, key)) ||
        required.some(key => !Object.hasOwn(args, key)) ||
        (Object.hasOwn(args, 'revision') && (typeof args.revision !== 'string' || !/^[0-9a-f]{64}$/u.test(args.revision)))) return issue('invalid');
    const { document: selector, ...input } = args;
    if (!validSelector(selector)) return issue('invalid');
    const current = this.#documents.get(selector);
    if (current?.busy) return issue('busy');
    if (!current && (!entry.tool.annotations.readOnlyHint || input.revision !== undefined)) return { kind: 'conflict' };
    const doc = current ?? this.#acquire(selector);
    if (!doc) return issue('busy');
    // Keep the whole open/read or edit operation exclusive, including the
    // gaps between individual requests to the adapter.
    doc.busy = true;
    try {
      if (!current) {
        const opened = await doc.open(selector);
        if (opened.kind !== 'document') return opened;
        if (this.#documents.get(selector) !== doc) return issue('unavailable');
      }
      const result = await entry.run(doc, input);
      return this.#documents.get(selector) === doc ? result : issue('unavailable');
    } finally { doc.busy = false; }
  }

  async invoke(name, args) {
    if (this.#state !== 'bound') return issue('unavailable');
    if (!args || typeof args !== 'object' || Array.isArray(args)) return issue('invalid');
    const result = name === 'document_status' ? await this.#status(args)
      : name === 'edit_documents' ? await this.#batch(args)
      : await this.#one(this.#tools.get(name), args);
    return this.#state === 'bound' ? result : issue('unavailable');
  }

  async #batch(args) {
    const { edits } = args;
    if (Object.keys(args).length !== 1 || !Array.isArray(edits) || !edits.length || edits.length > 16 ||
        edits.some(item => !validSelector(item?.document) || typeof item.target !== 'string' || !item.target ||
          typeof item.text !== 'string' || typeof item.revision !== 'string' || !/^[0-9a-f]{64}$/u.test(item.revision) ||
          Object.keys(item).length !== 4) ||
        new Set(edits.map(item => item.document.toLowerCase())).size !== edits.length) return issue('invalid');
    const results = [];
    for (const edit of edits) {
      if (this.#state !== 'bound') return issue('unavailable');
      const outcome = await this.#one(this.#tools.get('replace_text'), edit);
      results.push({ document: edit.document, ...outcome });
    }
    return { kind: 'batch', results };
  }
}

class WordDocument {
  busy = false;
  #id = randomBytes(32).toString('hex');

  close() {
    this.connection.close();
    this.snapshot = undefined;
  }

  async open(selector) {
    const result = await this.connection.request({ document: selector });
    if (result.kind !== 'document' || typeof result.name !== 'string' || !result.name) {
      this.close();
      return issue(result.kind === 'document' ? 'failed' : result.kind);
    }
    return result;
  }

  async read({ offset, revision }) {
    if (offset === 0 && revision === undefined) {
      this.snapshot = undefined;
      const body = await this.connection.request({ action: 'read' });
      if (body.kind !== 'text') return body;
      if (Buffer.byteLength(body.content) > limit) return { kind: 'tooLarge' };
      if (Buffer.byteLength(JSON.stringify(body.details)) > 49152) return { kind: 'tooLarge' };
      const hash = createHash('sha256').update(this.#id).update(body.stamp).update(body.content).digest('hex');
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
    }
    if (size > limit) return { kind: 'tooLarge' };
    return this.commit(view, { action: 'edit', changes });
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
    }
    return this.commit(view, { action: 'apply', name, input });
  }

  async commit(view, operation) {
    this.snapshot = undefined;
    const result = await this.connection.request({ ...operation, stamp: view.stamp });
    if (result.kind === 'applied') return { kind: 'applied', saved: false };
    return ['conflict', 'tooLarge'].includes(result.kind) ? result : issue(result.kind);
  }
}

module.exports = { WordLiveSession, issue };
