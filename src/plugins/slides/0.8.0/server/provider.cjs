#!/usr/bin/env node
'use strict';
const { randomBytes } = require('node:crypto');
const { createInterface } = require('node:readline');
const { OfficeDesktop } = require('./desktop.cjs');
const { OfficeSession, issue } = require('./live.cjs');
const { operations } = require('./operations.cjs');

const desktop = OfficeDesktop.fromHost();
const sessions = new Map();

const tool = {
  name: 'document_provider',
  description: 'Connect PowerPoint to a chat. Each live tool requires the exact document name or path.',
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
  // previous client so window authority never becomes part of a PowerPoint session.
  if (!input || typeof input !== 'object' || Array.isArray(input)) return issue('invalid');
  const handle = input.action === 'bind' || input.action === 'disconnect';
  if (Object.keys(input).length !== (handle ? 2 : 1) ||
      (handle && (typeof input.id !== 'string' || !/^[a-f0-9]{64}$/u.test(input.id)))) return issue('invalid');
  if (input.action === 'describe') return { kind: 'provider', version: 1, scope: 'application', name: 'Microsoft PowerPoint', available: !!desktop && await desktop.probe() };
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
const document = { type: 'string', minLength: 1, maxLength: 4096, description: 'Exact open PowerPoint name or full path from document_status. Use the same selector for reads and edits.' };
const revision = { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Revision returned by read_presentation.' };

function register(name, description, properties, required, readOnlyHint, run) {
  const inputSchema = { type: 'object', additionalProperties: false, properties: { document, ...properties }, required: ['document', ...required] };
  live.set(name, {
    tool: { name, description, inputSchema, annotations: { readOnlyHint }, _meta: { 'ash/toolNamespace': 'powerpoint', ui: { visibility: ['model'] } } },
    run,
  });
}

register('read_presentation', 'Read the named open PowerPoint presentation snapshot, including unsaved changes. For more pages pass next_offset as offset with the same revision.',
  { offset: { type: 'integer', minimum: 0, maximum: 524288 }, revision }, [], true,
  (doc, { offset = 0, revision }) => {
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

function slides(view) {
  return view.content.split('\n').filter(Boolean).map(line => JSON.parse(line));
}
inspect('list_slides', 'List slide numbers, visibility, shape counts and first text previews.',
  {}, view => slides(view).map(({ slide, slideId, hidden, shapeCount, textShapes }) =>
    ({ slide, slideId, hidden, shapeCount, preview: textShapes[0]?.text.slice(0, 160).replace(/[\uD800-\uDBFF]$/u, '') })));
inspect('find_text', 'Find case-sensitive text in top-level text shapes and small tables. Returns shape IDs and 1-based cell coordinates.',
  { query }, (view, { query }) => {
    const matches = [];
    for (const { slide, textShapes, objects } of slides(view)) {
      for (const { shapeId, text } of textShapes) if (text.includes(query)) matches.push({ slide, shapeId });
      for (const { shapeId, rows } of objects) {
        rows?.forEach((row, r) => row.forEach((text, c) => {
          if (text.includes(query)) matches.push({ slide, shapeId, row: r + 1, column: c + 1 });
        }));
      }
    }
    return matches;
  });
inspect('list_shapes', 'List top-level IDs, axis-aligned bounds in points and rotation for one slide.',
  { slide: { type: 'integer', minimum: 1, maximum: 300 } }, (view, { slide }) => {
    const page = slides(view).find(item => item.slide === slide);
    if (!page) return;
    return [...page.textShapes, ...page.objects].map(({ shapeId, type, left, top, width, height, rotation, zOrder }) =>
      ({ shapeId, type, left, top, width, height, rotation, zOrder }));
  });

const names = { format: 'format_text' };
for (const op of operations) {
  const name = names[op.name] ?? op.name.replace(/[A-Z]/gu, c => '_' + c.toLowerCase());
  register(name, op.description, { revision, ...op.properties }, ['revision', ...op.required], false,
    (doc, { revision, ...input }) => doc.apply({ revision, name: op.name, input }));
}

const status = {
  name: 'document_status',
  description: 'Check only the named open PowerPoint documents. Use a full path for ambiguous names.',
  inputSchema: { type: 'object', additionalProperties: false, required: ['documents'], properties: {
    documents: { type: 'array', minItems: 1, maxItems: 32, items: document },
  } },
  annotations: { readOnlyHint: true, openWorldHint: false }, _meta: live.get('read_presentation').tool._meta,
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
      reply(id, { result: { protocolVersion: params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'powerpoint-live', version: '0.8.0' } } });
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
