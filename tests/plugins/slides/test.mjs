import assert from 'node:assert/strict';
import { verifyProvider } from '../../office_provider.mjs';

await verifyProvider('slides', 'Microsoft PowerPoint', { slide: 1, shapeId: 2, bold: true });

if (['0.3.0', '0.4.0', '0.5.0', '0.5.1', '0.6.0', '0.6.1', '0.6.2', '0.6.3', '0.7.0', '0.8.0'].includes(process.argv[2])) {
  const { validate } = await import('../../../src/plugins/slides/' + process.argv[2] + '/server/operations.cjs');
  const frame = { slide: 1, left: 10, top: 12, width: 90, height: 60 };
  assert.ok(validate('addShape', { ...frame, shape: 'ellipse', fill: '#2299AA' }));
  assert.ok(!validate('addShape', { ...frame, shape: 'oval', fill: '#2299AA' }));
  assert.ok(!validate('moveShape', { ...frame, shapeId: 1, top: -1 }));
  assert.ok(!validate('addImage', { ...frame, png: '/tmp/image.png' }));
  const png = 'iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNUzuxgYGAAAAUNARa/vdbBAAAAAElFTkSuQmCC';
  assert.ok(validate('addImage', { ...frame, png }));
  assert.ok(!validate('addImage', { ...frame, png, path: 'test.png' }));
  assert.ok(!validate('addImage', { ...frame, png: png.slice(0, -4) }));
  assert.ok(!validate('addImage', { ...frame, png: png.repeat(1281) }));
  const wide = Buffer.from(png, 'base64');
  wide.writeUInt32BE(4097, 16);
  assert.ok(!validate('addImage', { ...frame, png: wide.toString('base64') }));
  assert.ok(!validate('setSlideHidden', { slide: 1, hidden: 1 }));
  assert.ok(!validate('addBlankSlide', { title: 'unsupported' }));
  assert.ok(validate('addTable', { ...frame, rows: [['Name', 'Units'], ['North', '']] }));
  for (const rows of [[], [[]], [['A'], ['B', 'C']], [[false]], [Array(13).fill('x')], Array(31).fill(['x'])]) {
    assert.ok(!validate('addTable', { ...frame, rows }));
  }
}

if (['0.5.0', '0.5.1', '0.6.0', '0.6.1', '0.6.2', '0.6.3', '0.7.0', '0.8.0'].includes(process.argv[2])) {
  const { validate } = await import('../../../src/plugins/slides/' + process.argv[2] + '/server/operations.cjs');
  const target = { slide: 1, shapeId: 3 };
  assert.ok(!validate('duplicateSlide', { slide: 301 }));
  assert.ok(!validate('setShapeOrder', { ...target, order: 'top' }));
  assert.ok(!validate('setShapeLine', { ...target, color: '#112233', weight: 0 }));
  assert.ok(!validate('setBullets', { ...target, enabled: 'true' }));
  assert.ok(!validate('setTableCellFill', { ...target, row: 31, column: 1, color: '#123456' }));
}
