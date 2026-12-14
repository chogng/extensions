'use strict';

// Public signatures and validation use the same field definitions. Only the
// provider knows what a Word operation means. The host never selects COM calls.
const field = (schema, check) => Object.assign(check, { schema });
const integer = (minimum, maximum) => field({ type: 'integer', minimum, maximum },
  x => Number.isInteger(x) && minimum <= x && x <= maximum);
const index = integer(1, 65535);
const line = field({ type: 'string', maxLength: 4096 }, x => typeof x === 'string' && x.length <= 4096 && !/[\p{Cc}\p{Cs}]/u.test(x));
const phrase = field({ type: 'string', minLength: 1, maxLength: 4096 }, x => line(x) && x.length > 0);
const flag = field({ type: 'boolean' }, x => typeof x === 'boolean');
const row = x => Array.isArray(x) && x.length > 0 && x.length <= 20 && x.every(line);
const color = field({ type: 'string', pattern: '^#[0-9a-fA-F]{6}$' },
  x => typeof x === 'string' && /^#[\da-f]{6}$/i.test(x));
const choice = (...values) => field({ type: 'string', enum: values }, x => values.includes(x));
const definitions = {
  insertParagraph: ['Insert one plain paragraph before or after the body paragraph containing a unique phrase.',
    { target: phrase, position: choice('before', 'after'), text: phrase }],
  formatParagraph: ['Set alignment, spacing before/after or indentation in points on the paragraph containing a unique phrase.',
    { target: phrase }, { align: choice('left', 'center', 'right', 'justify'), spaceBefore: integer(0, 1584),
      spaceAfter: integer(0, 1584), leftIndent: integer(0, 360), firstLineIndent: integer(0, 360) }],
  setPagination: ['Control page breaks and paragraph grouping for a unique phrase.',
    { target: phrase }, { pageBreakBefore: flag, keepTogether: flag, keepWithNext: flag }],
  highlightText: ['Highlight a unique phrase or remove its highlight.',
    { target: phrase, color: choice('yellow', 'green', 'cyan', 'pink', 'none') }],
  setTableHeader: ['Repeat the first row of a simple table on each page, or disable repetition.',
    { table: index, enabled: flag }],
  shadeCell: ['Set the background of one simple table cell.',
    { table: index, row: index, column: index, color }],
  format: ['Format a unique phrase. Include at least one property.',
    { target: phrase }, { bold: flag, italic: flag, underline: flag, font: field({ type: 'string', minLength: 1, maxLength: 64 }, x => phrase(x) && x.length <= 64),
      size: integer(1, 1638), color }],
  style: ['Set the paragraph containing a unique phrase. level 0 = Normal, 1–9 = Heading.',
    { target: phrase, level: integer(0, 9) }],
  insertTable: ['Append a rectangular table. rows is a 2D string array, up to 50 × 20.',
    { rows: field({ type: 'array', minItems: 1, maxItems: 50,
      items: { type: 'array', minItems: 1, maxItems: 20, items: line.schema } },
      x => Array.isArray(x) && x.length > 0 && x.length <= 50 && x.every(r => row(r) && r.length === x[0].length)) }],
  setCell: ['Replace one simple, unmerged table cell. All indexes start at 1.',
    { table: index, row: index, column: index, text: line }],
  addRow: ['Append one blank table row.', { table: index }],
  addColumn: ['Append one blank table column.', { table: index }],
  deleteRow: ['Remove one simple row. Keep at least one row.', { table: index, row: index }],
  deleteColumn: ['Remove one simple column. Keep at least one column.', { table: index, column: index }],
  comment: ['Add a comment on a unique phrase.', { target: phrase, text: phrase }],
  deleteComment: ['Remove one comment by its current 1-based index.', { index }],
  suggest: ['Replace a unique phrase as a tracked change, preserving the tracking setting.', { target: phrase, text: line }],
  trackChanges: ['Set Track Changes for future edits in Word.', { enabled: flag }],
  acceptRevision: ['Accept exactly one tracked revision by its current 1-based index.', { index }],
  rejectRevision: ['Reject exactly one tracked revision by its current 1-based index.', { index }],
  header: ['Set a simple primary header for one section. Linked sections are protected.', { section: index, text: line }],
  footer: ['Set a simple primary footer for one section. Linked sections are protected.', { section: index, text: line }],
  insertImage: ['Append an embedded PNG as base64 (96 KiB maximum). width is in points. Never supply a file path.',
    { png: field({ type: 'string', maxLength: 131000 }, x => typeof x === 'string' && x.length <= 131000 && /^iVBORw0KGgo[A-Za-z0-9+/]+=*$/.test(x)),
      width: integer(1, 500) }],
};

const operations = Object.entries(definitions).map(([name, [description, fields, options = {}]]) => ({
  name, description, required: Object.keys(fields),
  properties: Object.fromEntries(Object.entries({ ...fields, ...options }).map(([key, check]) => [key, check.schema])),
}));

function validate(name, input) {
  if (typeof name !== 'string' || !Object.hasOwn(definitions, name) ||
      !input || typeof input !== 'object' || Array.isArray(input) ||
      Buffer.byteLength(JSON.stringify(input)) > 131072) return false;
  const [, required, optional = {}] = definitions[name];
  const allowed = { ...required, ...optional };
  return Object.keys(required).every(key => Object.hasOwn(input, key)) &&
    (!Object.keys(optional).length || Object.keys(optional).some(key => Object.hasOwn(input, key))) &&
    Object.entries(input).every(([key, value]) => Object.hasOwn(allowed, key) && allowed[key](value));
}

module.exports = { operations, validate };
