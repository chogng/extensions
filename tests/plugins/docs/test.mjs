import assert from 'node:assert/strict';
import { verifyProvider } from '../../office_provider.mjs';

if (['0.7.0', '0.8.0', '0.9.0', '0.10.0', '0.10.1', '0.11.0', '0.12.0', '0.12.1', '0.12.2', '0.12.3', '0.13.0', '0.14.0'].includes(process.argv[2])) {
  await verifyProvider('docs', 'Microsoft Word', { target: '末尾', bold: true });
}

if (['0.10.0', '0.10.1', '0.11.0', '0.12.0', '0.12.1', '0.12.2', '0.12.3', '0.13.0', '0.14.0'].includes(process.argv[2])) {
  const { validate } = await import('../../../src/plugins/docs/' + process.argv[2] + '/server/operations.cjs');
  const target = '报告';
  assert.ok(validate('insertParagraph', { target, position: 'after', text: '小结' }));
  assert.ok(!validate('insertParagraph', { target, position: 'after', text: 'A\nB' }));
  assert.ok(!validate('formatParagraph', { target }));
  assert.ok(!validate('formatParagraph', { target, leftIndent: -1 }));
  assert.ok(validate('setPagination', { target, pageBreakBefore: false }));
  assert.ok(!validate('setPagination', { target, keepTogether: 1 }));
  assert.ok(!validate('highlightText', { target, color: 'orange' }));
  assert.ok(!validate('setTableHeader', { table: 0, enabled: true }));
  assert.ok(!validate('shadeCell', { table: 1, row: 1, column: 1, color: 'bad' }));
}

if (['0.13.0', '0.14.0'].includes(process.argv[2])) {
  const { WordLiveSession } = await import(`../../../src/plugins/docs/${process.argv[2]}/server/word-live.cjs`);
  const tools = new Map([['read_document', {
    tool: { annotations: { readOnlyHint: true }, inputSchema: { properties: { document: {} }, required: ['document'] } },
    run: doc => doc.read({ offset: 0 }),
  }]]);
  let started, finish;
  const reading = new Promise(resolve => { started = resolve; });
  const response = new Promise(resolve => { finish = resolve; });
  let opened = 0, closed = 0;
  const session = new WordLiveSession({
    open({ onClose, canRetire }) {
      opened++;
      return {
        async request({ document, action }) {
          assert.equal(canRetire(), false);
          if (document) return { kind: 'document', name: document };
          assert.equal(action, 'read');
          started();
          return response;
        },
        close() { closed++; onClose(); },
      };
    },
  }, tools);
  const read = () => session.invoke('read_document', { document: 'fixture' });
  assert.equal((await read()).kind, 'unavailable');
  assert.equal(opened, 0);
  assert.equal(session.bind().kind, 'bound');
  assert.equal(session.bind().kind, 'invalid');
  const pending = read();
  await reading;
  assert.equal((await read()).kind, 'busy');
  session.close();
  session.close();
  finish({ kind: 'text', content: 'late', details: {}, stamp: 'a'.repeat(64) });
  assert.equal((await pending).kind, 'unavailable');
  assert.equal(session.bind().kind, 'invalid');
  assert.equal(closed, 1);
}
