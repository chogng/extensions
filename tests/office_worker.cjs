// Preload only in the child running a live provider. No Office process
// or existing user document participates in these transport tests.
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

Object.defineProperty(process, 'platform', { value: 'win32' });
process.env.SystemRoot ||= '/test';
require('node:child_process').spawn = (command, args, options) => {
  assert.ok(command.endsWith('powershell.exe'));
  assert.ok(args.includes('-STA'));
  assert.equal(options.windowsHide, true);
  const worker = Object.assign(new EventEmitter(), {
    stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(),
    kill() { this.stdin.end(); this.stdout.end(); this.stderr.end(); },
  });
  const respond = reply => setImmediate(() => worker.stdout.write(JSON.stringify(reply) + '\n'));
  const content = 'a'.repeat(29999) + '🍐末尾';
  const stamp = 'version-1';
  respond({ kind: 'document', name: '测试' });
  createInterface({ input: worker.stdin }).on('line', line => {
    const request = JSON.parse(line);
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
      respond({ kind: 'applied' });
    }
  });
  return worker;
};
