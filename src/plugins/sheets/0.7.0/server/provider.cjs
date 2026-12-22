#!/usr/bin/env node
'use strict';
const { randomBytes } = require('node:crypto');
const { createInterface } = require('node:readline');
const { OfficeDesktop } = require('./desktop.cjs');
const { OfficeSession, issue } = require('./live.cjs');
const { operations, area, validSheet, dimensions } = require('./operations.cjs');

const desktop = OfficeDesktop.fromHost();
const sessions = new Map();

const tool = {
  name: 'document_provider',
  description: 'Connect Excel to a chat. Each live tool requires the exact document name or path.',
  inputSchema: {
    type: 'object', required: ['action'], additionalProperties: false,
    properties: {
      action: { type: 'string', enum: ['describe', 'connect', 'bind', 'disconnect'] },
      id: { type: 'string', pattern: '^[0-9a-f]{64}$' },
    },
  },
  _meta: { ui: { visibility: ['app'] } },
};

async function dispatch(input) {
  // Only the host owns grants. Reject extra fields even when talking to a
  // previous client so window authority never becomes part of an Excel session.
  if (!input || typeof input !== 'object' || Array.isArray(input)) return issue('invalid');
  const handle = input.action === 'bind' || input.action === 'disconnect';
  if (Object.keys(input).length !== (handle ? 2 : 1) ||
      (handle && (typeof input.id !== 'string' || !/^[a-f0-9]{64}$/u.test(input.id)))) return issue('invalid');
  if (input.action === 'describe') return { kind: 'provider', version: 1, scope: 'application', name: 'Microsoft Excel', available: !!desktop && await desktop.probe() };
  if (input.action === 'connect') {
    if (!desktop) return issue('unavailable');
    const id = randomBytes(32).toString('hex');
    sessions.set(id, new OfficeSession(desktop, live));
    return { kind: 'application', id };
  }
  if (!handle) return issue('invalid');
  const session = sessions.get(input.id);
  if (!session) return issue('unavailable');
  if (input.action === 'disconnect') {
    sessions.delete(input.id);
    session.close();
    return { kind: 'disconnected' };
  }
  return input.action === 'bind' ? session.bind() : issue('invalid');
}

const live = new Map();
const document = { type: 'string', minLength: 1, maxLength: 4096, description: 'Exact open Excel name or full path from document_status. Use the same selector for reads and edits.' };
const revision = { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Revision returned by read_range.' };

function register(name, description, properties, required, readOnlyHint, run) {
  const inputSchema = { type: 'object', additionalProperties: false, properties: { document, ...properties }, required: ['document', ...required] };
  live.set(name, {
    tool: { name, description, inputSchema, annotations: { readOnlyHint }, _meta: { 'ash/toolNamespace': 'excel', ui: { visibility: ['model'] } } },
    run,
  });
}

register('read_range', 'Read the specified Excel range (up to 1024 cells, default A1:H16 on the first visible worksheet), including unsaved changes. For more pages pass next_offset as offset with the same revision.',
  { ...area, offset: { type: 'integer', minimum: 0, maximum: 524288 }, revision }, [], true,
  (doc, { offset = 0, revision, sheet, range }) => {
    if (offset && (sheet !== undefined || range !== undefined)) return issue('invalid');
    if ((sheet !== undefined && !validSheet(sheet)) || (range !== undefined && !dimensions(range))) return issue('invalid');
    if (!Number.isSafeInteger(offset) || offset < 0 || offset > 524288 || (offset === 0) !== (revision === undefined)) return issue('invalid');
    return doc.read({ offset, revision });
  });

const query = { type: 'string', minLength: 1, maxLength: 256 };
const start = { type: 'integer', minimum: 1, maximum: 524289, default: 1 };

function inspect(name, description, fields, select) {
  register(name, description + ' Uses the cached revision. Continue with next_start as start.',
    { revision, ...fields, start }, ['revision', ...Object.keys(fields)], true,
    (doc, { revision, start = 1, ...args }) => {
      const view = doc.snapshot;
      if (!view || view.revision !== revision) return issue('conflict');
      if (!Number.isInteger(start) || start < 1 || start > 524289 ||
          ('query' in args && (typeof args.query !== 'string' || !args.query.length ||
            args.query.length > 256 || /\p{Cs}/u.test(args.query)))) return issue('invalid');
      const items = select(view, args);
      if (!items || (start > 1 && start > items.length)) return issue('invalid');
      const page = items.slice(start - 1, start + 49);
      return { kind: 'items', revision, items: page, count: items.length,
        ...(start - 1 + page.length < items.length && { next_start: start + page.length }) };
    });
}

function cells(view) {
  return JSON.parse(view.content).cells;
}
inspect('find_cells', 'Find case-sensitive substrings in raw values or formulas in the current view. Returns matching addresses.',
  { query }, (view, { query }) => cells(view)
    .filter(cell => String(cell.value ?? '').includes(query) || cell.formula?.includes(query))
    .map(({ address }) => ({ address })));
inspect('list_formulas', 'Locate formulas in this view, with the first 256 UTF-16 units of each expression.',
  {}, view => cells(view).filter(cell => cell.formula).map(({ address, formula }) =>
    ({ address, preview: formula.slice(0, 256).replace(/[\uD800-\uDBFF]$/u, '') })));
inspect('find_duplicates', 'Group repeated nonempty raw values by type and exact value. Returns the cell addresses in each group.',
  {}, view => {
    const groups = new Map();
    for (const { address, value } of cells(view)) {
      if (value == null || value === '') continue;
      if (!groups.has(value)) groups.set(value, []);
      groups.get(value).push(address);
    }
    return [...groups.values()].filter(group => group.length > 1).map(addresses => ({ addresses }));
  });
inspect('summarize_range', 'Summarize the full view by column, including date serials. Numeric aggregates omit text and booleans. Overflow returns null.',
  {}, view => {
    const columns = new Map();
    for (const { address, formula, value } of cells(view)) {
      const column = address.match(/^[A-Z]+/u)[0];
      if (!columns.has(column)) columns.set(column, { column, nonempty: 0, formulas: 0, numbers: 0, sum: 0 });
      const stats = columns.get(column);
      stats.nonempty++;
      if (formula) stats.formulas++;
      if (!Number.isFinite(value)) continue;
      stats.numbers++;
      stats.sum += value;
      stats.min = Math.min(stats.min ?? value, value);
      stats.max = Math.max(stats.max ?? value, value);
      stats.average = stats.sum / stats.numbers;
    }
    return [...columns.values()];
  });

const names = { format: 'format_range' };
for (const op of operations) {
  const name = names[op.name] ?? op.name.replace(/[A-Z]/gu, c => '_' + c.toLowerCase());
  register(name, op.description, { revision, ...op.properties }, ['revision', ...op.required], false,
    (doc, { revision, ...input }) => doc.apply({ revision, name: op.name, input }));
}

const status = {
  name: 'document_status',
  description: 'Check only the named open Excel documents. Use a full path for ambiguous names.',
  inputSchema: { type: 'object', additionalProperties: false, required: ['documents'], properties: {
    documents: { type: 'array', minItems: 1, maxItems: 32, items: document },
  } },
  annotations: { readOnlyHint: true, openWorldHint: false }, _meta: live.get('read_range').tool._meta,
};

function reply(id, body) {
  process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, ...body }) + '\n');
}

const reader = createInterface({ input: desktop?.input ?? process.stdin, crlfDelay: Infinity });
reader.on('close', () => {
  for (const session of sessions.values()) session.close();
  sessions.clear();
});
reader.on('line', async line => {
  let id = null;
  try {
    if (Buffer.byteLength(line) > 300000) throw new Error();
    const message = JSON.parse(line);
    id = message.id;
    if (id === undefined) return;
    const { method, params } = message;
    if (method === 'initialize') {
      reply(id, { result: { protocolVersion: params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'excel-live', version: '0.7.0' } } });
    } else if (method === 'tools/list') reply(id, { result: { tools: [tool, status, ...Array.from(live.values(), entry => entry.tool)] } });
    else if (method === 'ping') reply(id, { result: {} });
    else if (method === 'tools/call' && params?.name === tool.name) {
      const output = await dispatch(params.arguments);
      reply(id, { result: { content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else if (method === 'tools/call' && (live.has(params?.name) || params?.name === status.name)) {
      const session = sessions.get(params._meta?.['ash/document']);
      const output = session ? await session.invoke(params.name, params.arguments) : issue('unavailable');
      const isError = !['items', 'text', 'applied'].includes(output.kind);
      reply(id, { result: { isError, content: [{ type: 'text', text: JSON.stringify(output) }] } });
    } else reply(id, { error: { code: -32601, message: 'Unknown method or tool' } });
  } catch { reply(id, { error: { code: -32602, message: 'Invalid document request' } }); }
});
