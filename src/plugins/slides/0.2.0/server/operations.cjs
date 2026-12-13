'use strict';

const instructions = 'Microsoft PowerPoint, including unsaved and hidden slides. Read one JSON line per slide. Use the 1-based slide number and exact shapeId. Coordinates and sizes are in points. Only top-level text shapes are included. Read again after each operation. PowerPoint controls saving.';
const field = (schema, check) => Object.assign(check, { schema });
const integer = (minimum, maximum) => field({ type: 'integer', minimum, maximum },
  x => Number.isInteger(x) && minimum <= x && x <= maximum);
const phrase = field({ type: 'string', minLength: 1, maxLength: 4096 }, x => typeof x === 'string' && x.length > 0 && x.length <= 4096 && !/[\p{Cc}\p{Cs}]/u.test(x));
const text = field({ type: 'string', minLength: 1, maxLength: 8192 }, x => typeof x === 'string' && x.length > 0 && x.length <= 8192 && !/[\p{Cc}\p{Cs}]/u.test(x.replaceAll('\n', '')));
const flag = field({ type: 'boolean' }, x => typeof x === 'boolean');
const slide = integer(1, 300);
const selection = { slide, shapeId: integer(1, 2147483647) };
const definitions = {
  addSlide: ['Append a slide with a single-line title and optional body text. Separate paragraphs with LF.',
    { title: phrase }, { body: text }],
  addTextBox: ['Add a text box entirely within the slide. Use integer coordinates in points. Separate paragraphs with LF.',
    { slide, text, left: integer(0, 4032), top: integer(0, 4032), width: integer(1, 4032), height: integer(1, 4032) }],
  replaceText: ['Replace one unique phrase within the shape. Both target and text must be nonempty single lines.',
    { ...selection, target: phrase, text: phrase }],
  format: ['Set one or more properties on all the text of a single shape. Use boolean flags, a font name, size in whole points or #RRGGBB.',
    selection, { bold: flag, italic: flag, font: field({ type: 'string', minLength: 1, maxLength: 64 }, x => phrase(x) && x.length <= 64), size: integer(1, 400),
      color: field({ type: 'string', pattern: '^#[0-9a-fA-F]{6}$' }, x => typeof x === 'string' && /^#[\da-f]{6}$/i.test(x)) }],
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
