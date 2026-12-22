'use strict';
const { createHash, randomBytes } = require('node:crypto');
const { validate, instructions } = require('./operations.cjs');

const limit = 512 * 1024;
const messages = {
  unavailable: ['Live access unavailable. Check the application and permission.', '请检查应用和实时访问权限。'],
  closed: ['No matching open document.', '未找到匹配的打开文档。'],
  ambiguous: ['Specify the full path.', '请指定完整路径。'],
  unknown: ['The document state is unknown.', '无法确定文档状态。'],
  protected: ['Check for read-only or protected content.', '请检查只读状态或受保护的内容。'],
  busy: ['Wait for the current operation to finish.', '请等待当前操作完成。'],
  failed: ['Check the document and read again before retrying.', '请检查文档并重新读取后再试。'],
  invalid: ['Check the target and arguments in the latest snapshot.', '请检查最新快照中的目标和参数。'],
};
function issue(kind) {
  if (kind === 'conflict' || kind === 'tooLarge') return { kind };
  const [en, zh] = messages[kind] || messages.failed;
  return { kind, message: { en, 'zh-CN': zh } };
}

function validSelector(value) {
  return typeof value === 'string' && value.trim() && value.length <= 4096 && !/[\u0000-\u001f\p{Cs}]/u.test(value);
}

// A chat owns its own document references and snapshots. Only an explicit
// bind can enable calls. A closed session cannot be rebound.
class OfficeSession {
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
    const doc = new OfficeDocument();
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
      const result = await probe.connection.request({});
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
        const opened = await doc.open();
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
      : await this.#one(this.#tools.get(name), args);
    return this.#state === 'bound' ? result : issue('unavailable');
  }

}

class OfficeDocument {
  #id = randomBytes(32).toString('hex');

  close() {
    this.connection.close();
    this.snapshot = undefined;
  }

  async open() {
    const result = await this.connection.request({});
    if (result.kind !== 'document' || typeof result.name !== 'string' || !result.name) {
      this.close();
      return issue(result.kind === 'document' ? 'failed' : result.kind);
    }
    return result;
  }

  async read({ offset, revision }) {
    if (!offset) {
      this.snapshot = undefined;
      const result = await this.connection.request({});
      if (result.kind !== 'text') return issue(result.kind);
      const { content, details, stamp } = result;
      if (typeof content !== 'string' || !details || !/^[a-f0-9]{64}$/u.test(stamp)) return issue('failed');
      if (Buffer.byteLength(content) > limit || Buffer.byteLength(JSON.stringify(details)) > 49152) return issue('tooLarge');
      const hash = createHash('sha256').update(this.#id).update(stamp).update(content).digest('hex');
      this.snapshot = { content, details, stamp, revision: hash };
    } else if (!this.snapshot || this.snapshot.revision !== revision) return issue('conflict');
    const view = this.snapshot;
    if (offset > view.content.length || /[\uDC00-\uDFFF]/u.test(view.content[offset])) return issue('invalid');
    let end = Math.min(offset + 30000, view.content.length);
    if (end < view.content.length && /[\uD800-\uDBFF]/u.test(view.content[end - 1])) end--;
    return {
      kind: 'text', content: view.content.slice(offset, end), more: end < view.content.length, revision: view.revision,
      ...(end < view.content.length && { next_offset: end }), instructions, ...(offset === 0 && { details: view.details }),
    };
  }

  async apply({ name, input, revision }) {
    const view = this.snapshot;
    if (!view || view.revision !== revision) return issue('conflict');
    if (Buffer.byteLength(JSON.stringify(input)) > 131072 || !validate(name, input)) return issue('invalid');
    this.snapshot = undefined;
    const result = await this.connection.request({ stamp: view.stamp });
    return result.kind === 'applied' ? { kind: 'applied', saved: false } : issue(result.kind);
  }
}

module.exports = { OfficeSession, issue };
