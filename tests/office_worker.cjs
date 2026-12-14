// Preload only in the child running a live provider. No Office process
// or existing user document participates in these transport tests.
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

Object.defineProperty(process, 'platform', { value: 'win32' });
process.env.SystemRoot ||= '/test';
require('node:child_process').execFile = (command, args, options, done) => {
  assert.ok(command.endsWith('powershell.exe'));
  assert.equal(options.windowsHide, true);
  assert.match(args.at(-1), /GetTypeFromProgID\('Word.Application'\)/);
  assert.doesNotMatch(args.at(-1), /ActiveDocument|GetActiveObject|New-Object/);
  setImmediate(() => done(null));
};
require('node:child_process').spawn = (command, args, options) => {
  assert.ok(command.endsWith('powershell.exe'));
  assert.ok(args.includes('-STA'));
  assert.equal(options.windowsHide, true);
  const worker = Object.assign(new EventEmitter(), {
    stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(),
    kill() { this.stdin.end(); this.stdout.end(); this.stderr.end(); },
  });
  const respond = reply => setImmediate(() => worker.stdout.write(JSON.stringify(reply) + '\n'));
  let content = 'a'.repeat(29999) + '🍐末尾';
  const stamp = 'version-1';
  const targeted = args.at(-1).includes('Find-WordDocument');
  if (!targeted) respond({ kind: 'document', name: '测试' });
  createInterface({ input: worker.stdin }).on('line', line => {
    const request = JSON.parse(line);
    if (targeted && request.document) return respond({ kind: 'document', name: request.document });
    if (request.action === 'read') {
      respond({ kind: 'text', content, stamp, details: { count: 1 } });
    } else {
      if (request.action === 'edit') {
        assert.equal(request.expected, content);
        assert.equal(request.stamp, stamp);
        assert.equal(request.changes.length, 1);
        return respond({ kind: 'applied' });
      }
      assert.equal(request.action, 'apply');
      assert.equal(request.expected, content);
      assert.equal(request.stamp, stamp);
      assert.equal(request.name, 'format');
      assert.equal(request.input.bold, true);
      if (request.input.sheet) content = JSON.stringify({ cells: [
        { address: 'A1', value: '末尾' }, { address: 'B1', value: 6 },
        { address: 'B2', formula: '=B1', value: 6 },
      ] });
      if (request.input.slide) content = JSON.stringify({
        slide: 1, textShapes: [{ shapeId: 2, text: 'Title' }], objects: [{ shapeId: 3, rows: [['末尾']] }],
      });
      respond({ kind: 'applied' });
    }
  });
  return worker;
};
