'use strict';
// Emulate a host-approved MCP invocation independently of the plugin's
// channel messages. An adapter may send only a snapshot stamp.
const assert = require('node:assert/strict');
const { AsyncLocalStorage } = require('node:async_hooks');
const { EventEmitter } = require('node:events');
const { createInterface } = require('node:readline');
const { PassThrough } = require('node:stream');

Object.defineProperty(process, 'platform', { value: 'win32' });
const invocation = new AsyncLocalStorage();
const input = new PassThrough();
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
lines.on('close', () => input.end());
lines.on('line', line => {
  const { params } = JSON.parse(line);
  invocation.run(params, () => input.write(line + '\n'));
});

exports.input = input;
exports.probe = async () => true;
exports.open = () => {
  const owner = invocation.getStore()._meta['ash/document'];
  const worker = Object.assign(new EventEmitter(), {
    stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(),
    kill() { this.stdin.end(); this.stdout.end(); this.stderr.end(); },
  });
  const respond = value => setImmediate(() => {
    if (!worker.stdout.writableEnded) worker.stdout.write(JSON.stringify(value) + '\n');
  });
  const stamp = 'a'.repeat(64);
  let selected;
  let content = 'a'.repeat(29999) + '🍐末尾';
  createInterface({ input: worker.stdin }).on('line', line => {
    const { name, arguments: args, _meta } = invocation.getStore();
    assert.equal(_meta['ash/document'], owner);
    const frame = JSON.parse(line);
    if (name === 'document_status') {
      assert.deepEqual(frame, {});
      assert.equal(selected, undefined);
      return respond({ kind: 'items', documents: args.documents.map(document => ({ document, state: 'live' })) });
    }
    const target = name === 'edit_documents' ? args.edits.find(edit => edit.document === selected) : args;
    if (['read_document', 'list_comments', 'list_revisions', 'read_range', 'read_presentation'].includes(name)) {
      assert.deepEqual(frame, {});
      if (!selected) {
        selected = target.document;
        return respond({ kind: 'document', name: selected });
      }
      assert.equal(target.document, selected);
      return respond({ kind: 'text', content, stamp, details: { count: 1 } });
    }
    assert.deepEqual(frame, { stamp });
    assert.equal(target.document, selected);
    if (name === 'format_text' || name === 'format_range') assert.equal(target.bold, true);
    if (target.sheet) content = JSON.stringify({ cells: [
      { address: 'A1', value: '末尾' }, { address: 'B1', value: 6 },
      { address: 'B2', formula: '=B1', value: 6 },
    ] });
    if (target.slide) content = JSON.stringify({
      slide: 1, textShapes: [{ shapeId: 2, text: 'Title' }], objects: [{ shapeId: 3, rows: [['末尾']] }],
    });
    respond({ kind: 'applied' });
  });
  return worker;
};
