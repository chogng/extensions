import assert from 'node:assert/strict';
import { verifyProvider } from '../../office_provider.mjs';

if (['0.7.0', '0.8.0', '0.9.0', '0.10.0', '0.10.1', '0.11.0', '0.12.0', '0.12.1', '0.12.2', '0.12.3'].includes(process.argv[2])) {
  await verifyProvider('docs', 'Microsoft Word', { target: '末尾', bold: true });
}

if (['0.10.0', '0.10.1', '0.11.0', '0.12.0', '0.12.1', '0.12.2', '0.12.3'].includes(process.argv[2])) {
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
