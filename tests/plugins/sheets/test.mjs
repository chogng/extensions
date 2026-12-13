import assert from 'node:assert/strict';
import { verifyProvider } from '../../office_provider.mjs';

await verifyProvider('sheets', 'Microsoft Excel', { sheet: '收入', range: 'B2', bold: true });

const { validate } = await import('../../../src/plugins/sheets/' + process.argv[2] + '/server/operations.cjs');
const target = { sheet: '收入', range: 'B2' };
for (const formula of ['=SUM(B3:B6)', '=ROUND(AVERAGE(C10:C20)*1.5,2)', '=-(1+B1)^2', '=10%+LOG10']) {
  assert.equal(validate('setFormula', { ...target, formula }), true, formula);
}
for (const formula of ['=LOG10(A1)', '=A1(2)', '=1+2)', '=SUM(A1,)', '=ROUND(A2)', '=A1:', '=XFE1', '=A1048577',
  '=SUM(!A1)', '=A1 A2', '=1+', '=12.3.4', '=SUM()', '=Sheet2!A3', '=SUM([book.xlsx]A2)']) {
  assert.equal(validate('setFormula', { ...target, formula }), false, formula);
}
assert.equal(validate('setValues', { ...target, values: [['=1+1']] }), true);
assert.equal(validate('setValues', { ...target, values: [['one', 'two']] }), false);
assert.equal(validate('format', { ...target, range: 'A1:Z300', italic: true }), false);
assert.equal(validate('format', { ...target, fill: 'invalid' }), false);

if (['0.3.0', '0.4.0'].includes(process.argv[2])) {
  const area = { sheet: '预算', range: 'D2:D3' };
  assert.ok(validate('setFormulas', { ...area, formulas: [['=A2*2'], ['=A3*2']] }));
  assert.ok(!validate('setFormulas', { ...area, formulas: [['=A2*2'], ['=INDIRECT(A3)']] }));
  assert.ok(!validate('setFormulas', { ...area, formulas: [['=A2*2']] }));
  assert.ok(validate('clearRange', area));
  assert.ok(!validate('clearRange', { ...area, values: [] }));
  assert.ok(validate('format', { ...area, color: '#112233', size: 14, wrap: false, align: 'center' }));
  assert.ok(!validate('format', { ...area, align: 'middle' }));
  assert.ok(!validate('format', { ...area, size: 14.5 }));
}
