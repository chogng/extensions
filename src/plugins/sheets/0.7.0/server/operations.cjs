'use strict';

const instructions = 'Excel raw values include date serials. Omitted cells in the range are blank. Use the same document and exact sheet name. Write only within the range just read. Read again after each edit. Excel controls saving. Automation may clear undo history.';

const formats = ['0', '0.00', '#,##0', '#,##0.00', '0%', '0.00%', 'yyyy-mm-dd'];
const area = {
  sheet: { type: 'string', minLength: 1, maxLength: 31 },
  range: { type: 'string', description: 'Uppercase A1 address or rectangular range in the current snapshot.' },
};
const color = { type: 'string', pattern: '^#[0-9a-fA-F]{6}$' };
const alignments = ['left', 'center', 'right'];
const layout = {
  setColumnWidth: ['Set entire column widths (1–255 character units). Identify columns using a single row.', { width: { type: 'integer', minimum: 1, maximum: 255 } }],
  setRowHeight: ['Set entire row heights (1–409 points). Identify rows using a single column.', { height: { type: 'integer', minimum: 1, maximum: 409 } }],
  autoFitColumns: ['Fit entire column widths using only the cells in the specified range.', {}],
  autoFitRows: ['Fit entire row heights using only the cells in the specified range.', {}],
  setBorders: ['Set thin grid or outline borders in #RRGGBB.', { style: { type: 'string', enum: ['grid', 'outline'] }, color }],
  clearFill: ['Remove direct fill from a range without changing its contents or other styles.', {}],
  setTextRotation: ['Rotate cell text by -90 to 90 degrees.', { degrees: { type: 'integer', minimum: -90, maximum: 90 } }],
  setVerticalAlignment: ['Set vertical alignment in a range.', { align: { type: 'string', enum: ['top', 'center', 'bottom'] } }],
  sortRange: ['Sort only this rectangle by one 1-based relative column. Specify whether row one is a header. Include every related column.',
    { column: { type: 'integer', minimum: 1, maximum: 1024 }, order: { type: 'string', enum: ['ascending', 'descending'] }, header: { type: 'boolean' } }],
};
const operations = [
  ...Object.entries(layout).map(([name, [description, fields]]) => ({
    name, description, properties: { ...area, ...fields }, required: ['sheet', 'range', ...Object.keys(fields)],
  })),
  { name: 'setValues', required: ['sheet', 'range', 'values'],
    properties: { ...area, values: { type: 'array', items: { type: 'array',
      items: { type: ['string', 'number', 'boolean', 'null'] } } } },
    description: 'Set {sheet, range, values}. Supply a rectangular array of rows matching the range. Strings are literal. Use numbers, booleans or null to clear. Replaces existing formulas.' },
  { name: 'setFormula', required: ['sheet', 'range', 'formula'],
    properties: { ...area, formula: { type: 'string', maxLength: 512, pattern: '^=' } },
    description: 'Set {sheet, range, formula} in one cell. Start with = and use local A1 references, arithmetic, SUM, MIN, MAX, COUNT, AVERAGE or ROUND. Example =SUM(B2:B9).' },
  { name: 'setFormulas', required: ['sheet', 'range', 'formulas'],
    properties: { ...area, formulas: { type: 'array', minItems: 1, maxItems: 1024, items: { type: 'array',
      minItems: 1, maxItems: 1024, items: { type: 'string', maxLength: 512, pattern: '^=' } } } },
    description: 'Write a rectangular grid of formulas matching the range. Supply each formula explicitly using the same local arithmetic and aggregate functions as set_formula.' },
  { name: 'clearRange', required: ['sheet', 'range'], properties: area,
    description: 'Remove values and formulas inside the indicated range. Keep cell formatting.' },
  { name: 'format', required: ['sheet', 'range'],
    properties: { ...area, bold: { type: 'boolean' }, italic: { type: 'boolean' },
      fill: color, color, size: { type: 'integer', minimum: 1, maximum: 400 },
      align: { type: 'string', enum: alignments }, wrap: { type: 'boolean' }, numberFormat: { type: 'string', enum: formats } },
    description: 'Format a range with bold, italic, size in points, text color or fill (#RRGGBB), align, wrap or numberFormat (0, 0.00, #,##0, #,##0.00, 0%, 0.00% or yyyy-mm-dd).' },
];

function point(address) {
  const match = /^([A-Z]{1,3})([1-9]\d{0,6})$/u.exec(address);
  if (!match) return;
  const col = [...match[1]].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
  const row = Number(match[2]);
  if (col <= 16384 && row <= 1048576) return { row, col };
}

function literal(value) {
  return value === null || typeof value === 'boolean' ||
    (Number.isFinite(value) && Math.abs(value) <= 1e307) ||
    (typeof value === 'string' && value.length > 0 && value.length <= 4096 && !/[\u0000-\u0009\u000b-\u001f\p{Cs}]/u.test(value));
}

// Restrict formulas to arithmetic, local references and a few aggregate functions.
function formula(value) {
  if (typeof value !== 'string' || !value.startsWith('=') || value.length > 512) return false;
  const tokens = value.slice(1).match(/(?:SUM|MIN|MAX|COUNT|AVERAGE|ROUND)(?=\()|[A-Z]{1,3}\d+|\d+(?:\.\d+)?|[()+*/^,:%-]/gu);
  if (!tokens || tokens.join('') !== value.slice(1)) return false;
  // A name ending in digits (for example LOG10) can be a valid address.
  // Only an allowlisted function can precede a parenthesized argument list.
  let cursor = 0;
  function expression() {
    do {
      if (['+', '-'].includes(tokens[cursor])) cursor++;
      const token = tokens[cursor++];
      if (!token) return false;
      if (token === '(' || /^[A-Z]+$/u.test(token)) {
        if (token !== '(') cursor++; // The opening parenthesis is guaranteed by the tokenizer.
        if (!expression()) return false;
        let argc = 1;
        while (token !== '(' && tokens[cursor] === ',') {
          cursor++;
          if (!expression()) return false;
          argc++;
        }
        if (tokens[cursor++] !== ')' || (token === 'ROUND' && argc !== 2)) return false;
      } else if (point(token)) {
        if (tokens[cursor] === ':') {
          cursor++;
          if (!point(tokens[cursor++])) return false;
        }
      } else if (!/^\d/u.test(token)) return false;
      if (tokens[cursor] === '%') cursor++;
      if (!['+', '-', '*', '/', '^'].includes(tokens[cursor])) return true;
      cursor++;
    } while (cursor < tokens.length);
    return false;
  }
  return expression() && cursor === tokens.length;
}

function validSheet(sheet) {
  return typeof sheet === 'string' && sheet.length > 0 && sheet.length <= 31 && !/[\p{Cc}\p{Cs}]/u.test(sheet);
}

function dimensions(range) {
  if (typeof range !== 'string') return;
  const [start, end = start, extra] = range.split(':');
  const a = point(start), b = point(end);
  if (!a || !b || extra !== undefined) return;
  const rows = b.row - a.row + 1, cols = b.col - a.col + 1;
  if (rows >= 1 && cols >= 1 && rows * cols <= 1024) return { rows, cols };
}

function validate(name, input) {
  const size = dimensions(input.range);
  if (!validSheet(input.sheet) || !size) return false;
  const { rows, cols } = size;
  const fields = Object.keys(input).filter(key => key !== 'sheet' && key !== 'range');
  if (Object.hasOwn(layout, name)) {
    const rules = layout[name][1];
    if (fields.length !== Object.keys(rules).length || !Object.entries(rules).every(([key, rule]) => {
      const value = input[key];
      if (rule.enum) return rule.enum.includes(value);
      if (rule.type === 'integer') return Number.isInteger(value) && value >= rule.minimum && value <= rule.maximum;
      if (rule.type === 'boolean') return typeof value === 'boolean';
      return typeof value === 'string' && new RegExp(rule.pattern, 'u').test(value);
    })) return false;
    if (name === 'setColumnWidth') return rows === 1;
    if (name === 'setRowHeight') return cols === 1;
    if (name === 'sortRange') return input.column <= cols && rows >= (input.header ? 3 : 2);
    return true;
  }
  if (name === 'clearRange') return fields.length === 0;
  if (name === 'setValues' || name === 'setFormulas') {
    const key = name === 'setValues' ? 'values' : 'formulas';
    const grid = input[key];
    return fields.length === 1 && fields[0] === key && Array.isArray(grid) && grid.length === rows &&
      grid.every(row => Array.isArray(row) && row.length === cols && row.every(key === 'values' ? literal : formula));
  }
  if (name === 'setFormula') {
    return rows === 1 && cols === 1 && fields.length === 1 && fields[0] === 'formula' && formula(input.formula);
  }
  return name === 'format' && fields.length > 0 && fields.every(key => {
    const value = input[key];
    if (key === 'align') return alignments.includes(value);
    if (key === 'size') return Number.isInteger(value) && value >= 1 && value <= 400;
    if (key === 'fill' || key === 'color') return typeof value === 'string' && /^#[\da-f]{6}$/iu.test(value);
    if (key === 'numberFormat') return formats.includes(value);
    return (key === 'italic' || key === 'bold' || key === 'wrap') && typeof value === 'boolean';
  });
}

module.exports = { operations, validate, instructions, area, validSheet, dimensions };
