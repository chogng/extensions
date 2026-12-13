'use strict';

const instructions = 'Microsoft Excel. This is a snapshot of the indicated range on the active worksheet. Cells omitted inside this range are blank. Values are raw, including date serials. For another range, select it in Excel and read again. Supply the exact sheet name and an uppercase A1 range inside this view. Read again after every edit. Excel controls saving. Automation may clear undo history.';

const formats = ['0', '0.00', '#,##0', '#,##0.00', '0%', '0.00%', 'yyyy-mm-dd'];
const area = {
  sheet: { type: 'string', minLength: 1, maxLength: 31 },
  range: { type: 'string', description: 'Uppercase A1 address or rectangular range in the current snapshot.' },
};
const operations = [
  { name: 'setValues', required: ['sheet', 'range', 'values'],
    properties: { ...area, values: { type: 'array', items: { type: 'array',
      items: { type: ['string', 'number', 'boolean', 'null'] } } } },
    description: 'Set {sheet, range, values}. Supply a rectangular array of rows matching the range. Strings are literal. Use numbers, booleans or null to clear. Replaces existing formulas.' },
  { name: 'setFormula', required: ['sheet', 'range', 'formula'],
    properties: { ...area, formula: { type: 'string', maxLength: 512, pattern: '^=' } },
    description: 'Set {sheet, range, formula} in one cell. Start with = and use local A1 references, arithmetic, SUM, MIN, MAX, COUNT, AVERAGE or ROUND. Example =SUM(B2:B9).' },
  { name: 'format', required: ['sheet', 'range'],
    properties: { ...area, bold: { type: 'boolean' }, italic: { type: 'boolean' },
      fill: { type: 'string', pattern: '^#[0-9a-fA-F]{6}$' }, numberFormat: { type: 'string', enum: formats } },
    description: 'Set {sheet, range} with at least one of bold or italic (boolean), fill (#RRGGBB), numberFormat (0, 0.00, #,##0, #,##0.00, 0%, 0.00% or yyyy-mm-dd).' },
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

function validate(name, input) {
  const { sheet, range } = input;
  if (typeof sheet !== 'string' || !sheet || sheet.length > 31 || /[\p{Cc}\p{Cs}]/u.test(sheet) || typeof range !== 'string') return false;
  const [start, end = start, extra] = range.split(':');
  const a = point(start), b = point(end);
  if (!a || !b || extra !== undefined) return false;
  const rows = b.row - a.row + 1, cols = b.col - a.col + 1;
  if (rows < 1 || cols < 1 || rows * cols > 1024) return false;
  const fields = Object.keys(input).filter(key => key !== 'sheet' && key !== 'range');
  if (name === 'setValues') {
    return fields.length === 1 && fields[0] === 'values' && Array.isArray(input.values) && input.values.length === rows &&
      input.values.every(row => Array.isArray(row) && row.length === cols && row.every(literal));
  }
  if (name === 'setFormula') {
    return start === end && fields.length === 1 && fields[0] === 'formula' && formula(input.formula);
  }
  return name === 'format' && fields.length > 0 && fields.every(key => {
    const value = input[key];
    if (key === 'fill') return typeof value === 'string' && /^#[\da-f]{6}$/iu.test(value);
    if (key === 'numberFormat') return formats.includes(value);
    return (key === 'italic' || key === 'bold') && typeof value === 'boolean';
  });
}

module.exports = { operations, validate, instructions };
