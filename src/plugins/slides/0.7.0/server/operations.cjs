'use strict';

const instructions = 'Microsoft PowerPoint, including unsaved and hidden slides. Read one JSON line per slide. Use the 1-based slide number and exact shapeId. Coordinates and sizes are in points. textShapes contains text. objects includes other top-level bounds and small table rows. Notes, chart data and grouped content are omitted. Read again after each operation. PowerPoint controls saving.';
const field = (schema, check) => Object.assign(check, { schema });
const integer = (minimum, maximum) => field({ type: 'integer', minimum, maximum },
  x => Number.isInteger(x) && minimum <= x && x <= maximum);
const phrase = field({ type: 'string', minLength: 1, maxLength: 4096 }, x => typeof x === 'string' && x.length > 0 && x.length <= 4096 && !/[\p{Cc}\p{Cs}]/u.test(x));
const text = field({ type: 'string', minLength: 1, maxLength: 8192 }, x => typeof x === 'string' && x.length > 0 && x.length <= 8192 && !/[\p{Cc}\p{Cs}]/u.test(x.replaceAll('\n', '')));
const flag = field({ type: 'boolean' }, x => typeof x === 'boolean');
const slide = integer(1, 300);
const selection = { slide, shapeId: integer(1, 2147483647) };
const placement = { left: integer(0, 4032), top: integer(0, 4032), width: integer(1, 4032), height: integer(1, 4032) };
const choice = (...values) => field({ type: 'string', enum: values }, x => values.includes(x));
const color = field({ type: 'string', pattern: '^#[0-9a-fA-F]{6}$' }, x => typeof x === 'string' && /^#[\da-f]{6}$/i.test(x));
const style = {
  bold: flag, italic: flag, size: integer(1, 400), color, align: choice('left', 'center', 'right'),
  font: field({ type: 'string', minLength: 1, maxLength: 64 }, x => phrase(x) && x.length <= 64),
};
const cell = field({ type: 'string', maxLength: 512 }, x => x === '' || (phrase(x) && x.length <= 512));
const rows = field({
  type: 'array', minItems: 1, maxItems: 30,
  items: { type: 'array', minItems: 1, maxItems: 12, items: cell.schema },
}, x => Array.isArray(x) && x.length >= 1 && x.length <= 30 &&
  x.every(row => Array.isArray(row) && row.length > 0 && row.length <= 12 && row.length === x[0].length && row.every(cell)));

const png = field({ type: 'string', maxLength: 122880, pattern: '^iVBORw0KGgo[A-Za-z0-9+/]+={0,2}$' }, value => {
  if (typeof value !== 'string' || value.length > 122880 || !value.startsWith('iVBORw0KGgo')) return false;
  const bytes = Buffer.from(value, 'base64');
  return bytes.length >= 45 && bytes.toString('base64') === value &&
    bytes.readUInt32BE(8) === 13 && bytes.toString('latin1', 12, 16) === 'IHDR' &&
    [16, 20].every(offset => bytes.readUInt32BE(offset) >= 1 && bytes.readUInt32BE(offset) <= 4096) &&
    bytes.subarray(-12).toString('hex') === '0000000049454e44ae426082';
});

const definitions = {
  duplicateSlide: ['Copy a slide immediately after the original, including its notes and objects. Re-read slide numbers.', { slide }],
  restoreMasterBackground: ['Use the master background again on one slide.', { slide }],
  rotateShape: ['Set clockwise rotation in degrees for a text box, AutoShape or picture.', { ...selection, degrees: integer(0, 359) }],
  setShapeFill: ['Set a solid fill on a text box or AutoShape.', { ...selection, color }],
  setShapeLine: ['Set the outline color and weight in points on a text box or AutoShape.', { ...selection, color, weight: integer(1, 20) }],
  setShapeOrder: ['Change the stacking order of a top-level shape.', { ...selection, order: choice('front', 'back', 'forward', 'backward') }],
  setBullets: ['Show or hide bullets in all paragraphs of a text shape.', { ...selection, enabled: flag }],
  setTableCellFill: ['Set the solid background of an ordinary table cell.', { ...selection, row: integer(1, 30), column: integer(1, 12), color }],
  addSlide: ['Append a slide with a single-line title and optional body text. Separate paragraphs with LF.',
    { title: phrase }, { body: text }],
  addBlankSlide: ['Append a blank slide for custom layouts.', {}],
  moveSlide: ['Move a slide to its final 1-based position. Re-read slide numbers afterward.', { slide, position: slide }],
  setSlideHidden: ['Hide a slide during playback or show it again.', { slide, hidden: flag }],
  setBackground: ['Replace one slide background with a solid #RRGGBB color.', { slide, color }],
  addTextBox: ['Insert a styled text box inside the slide in points. Separate paragraphs with LF.',
    { slide, text, ...placement }, style],
  addImage: ['Embed a base64 PNG (up to 90 KiB, 4096 pixels per side). Center it within the rectangle in points, preserving proportions without cropping.',
    { slide, ...placement, png }],
  addShape: ['Insert a solid shape inside the slide in points. Use #RRGGBB fill and optional outline.',
    { slide, ...placement, shape: choice('rectangle', 'roundedRectangle', 'ellipse', 'triangle', 'rightArrow'), fill: color },
    { line: color }],
  moveShape: ['Position and resize a top-level text box or AutoShape in points.', { ...selection, ...placement }],
  addTable: ['Insert an editable table in points. Supply equal-length rows of strings and optional #RRGGBB header fill.',
    { slide, ...placement, rows }, { headerFill: color }],
  setTableCell: ['Replace text in one ordinary table cell. Row and column are 1-based.',
    { ...selection, row: integer(1, 30), column: integer(1, 12), text: cell }],
  replaceText: ['Replace one unique phrase within the shape. Both target and text must be nonempty single lines.',
    { ...selection, target: phrase, text: phrase }],
  format: ['Set one or more text properties across a shape. Use whole points and #RRGGBB.', selection, style],
};

const operations = Object.entries(definitions).map(([name, [description, fields, options = {}]]) => ({
  name, description, required: Object.keys(fields),
  properties: Object.fromEntries(Object.entries({ ...fields, ...options }).map(([key, check]) => [key, check.schema])),
}));

function validate(name, input) {
  if (typeof name !== 'string' || !Object.hasOwn(definitions, name) ||
      !input || typeof input !== 'object' || Array.isArray(input)) return false;
  const [, fields, options = {}] = definitions[name];
  const validators = { ...fields, ...options };
  return Object.keys(fields).every(key => Object.hasOwn(input, key)) &&
    (name !== 'format' || Object.keys(options).some(key => Object.hasOwn(input, key))) &&
    Object.entries(input).every(([key, value]) => Object.hasOwn(validators, key) && validators[key](value));
}

module.exports = { operations, validate, instructions };
