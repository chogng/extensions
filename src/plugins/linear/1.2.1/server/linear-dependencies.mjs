#!/usr/bin/env node
const identifier = { type: 'string', pattern: '^[A-Za-z0-9_-]{1,64}$' };
const tool = {
  name: 'analyze_dependencies',
  description: 'Analyze supplied open Linear issues and unresolved blockers locally. Return ready issues, direct blockers, missing references and cycle members.',
  inputSchema: {
    type: 'object', required: ['issues'], additionalProperties: false,
    properties: { issues: { type: 'array', minItems: 1, maxItems: 250, items: {
      type: 'object', required: ['id', 'blockedBy'], additionalProperties: false,
      properties: { id: identifier, blockedBy: { type: 'array', maxItems: 50, uniqueItems: true, items: identifier } },
    } } },
  },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
};

function analyze(args) {
  const issues = args?.issues;
  if (!Array.isArray(issues) || Object.keys(args).length !== 1 || !issues.length || issues.length > 250) throw new Error();
  const graph = new Map();
  const valid = id => typeof id === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(id);
  for (const issue of issues) {
    const { id, blockedBy } = issue;
    if (Object.keys(issue).length !== 2 || !valid(id) || graph.has(id) || !Array.isArray(blockedBy) ||
        blockedBy.length > 50 || !blockedBy.every(valid) || new Set(blockedBy).size !== blockedBy.length) throw new Error();
    graph.set(id, blockedBy);
  }
  const ready = [], blocked = [], cyclic = [];
  const missing = new Set();
  for (const [id, blockers] of graph) {
    if (!blockers.length) {
      ready.push(id);
      continue;
    }
    blocked.push({ id, blockedBy: blockers });
    for (const key of blockers) if (!graph.has(key)) missing.add(key);
    // A downstream issue is cyclic only if it can reach itself.
    const seen = new Set();
    const stack = [...blockers];
    while (stack.length) {
      const key = stack.pop();
      if (key === id) {
        cyclic.push(id);
        break;
      }
      if (!seen.has(key) && graph.has(key)) stack.push(...graph.get(key));
      seen.add(key);
    }
  }
  return { ready, blocked, missing: [...missing], cyclic };
}

const protocolVersions = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
let initialized = false;
let ready = false;
function respond(id, response) {
  return process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, ...response }) + '\n');
}
function error(id, code, message) {
  return respond(id, { error: { code, message } });
}
function dispatch(line) {
  let request;
  try { request = JSON.parse(line); } catch { return error(null, -32700, 'Parse error'); }
  if (request?.jsonrpc !== '2.0' || typeof request.method !== 'string') return error(null, -32600, 'Invalid request');
  const { id, method, params } = request;
  if (id === undefined) {
    if (initialized && method === 'notifications/initialized') ready = true;
    return true;
  }
  if (typeof id !== 'string' && !Number.isSafeInteger(id)) return error(null, -32600, 'Invalid request id');
  if (method === 'initialize' && !initialized && typeof params?.protocolVersion === 'string') {
    initialized = true;
    return respond(id, { result: {
      protocolVersion: protocolVersions.includes(params.protocolVersion) ? params.protocolVersion : protocolVersions[0],
      capabilities: { tools: {} }, serverInfo: { name: 'linear-dependencies', version: '1.2.1' }
    } });
  }
  if (method === 'ping') return respond(id, { result: {} });
  if (!ready) return error(id, -32600, 'Initialize the server first');
  if (method === 'tools/list') return respond(id, { result: { tools: [tool] } });
  if (method !== 'tools/call') return error(id, -32601, 'Method not found');
  if (params?.name !== tool.name) return error(id, -32602, 'Unknown tool');
  try {
    const result = analyze(params.arguments);
    return respond(id, { result: { content: [{ type: 'text', text: JSON.stringify(result) }] } });
  } catch {
    return respond(id, { result: { isError: true, content: [{ type: 'text', text: 'Check the input against the tool schema.' }] } });
  }
}

// Bound one JSON-RPC message even if the peer never sends a newline.
let pending = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) {
  pending += chunk;
  let newline;
  while ((newline = pending.indexOf('\n')) !== -1) {
    const line = pending.slice(0, newline);
    pending = pending.slice(newline + 1);
    if (line.length > 524288) process.exit(1);
    if (line.trim() && !dispatch(line)) await new Promise(resolve => process.stdout.once('drain', resolve));
  }
  if (pending.length > 524288) process.exit(1);
}
