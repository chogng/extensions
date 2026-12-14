#!/usr/bin/env node
const conclusions = ['success', 'failure', 'neutral', 'cancelled', 'skipped', 'timed_out',
  'action_required', 'stale', 'startup_failure'];
const statuses = ['queued', 'in_progress', 'completed', 'waiting', 'requested', 'pending'];
const tool = {
  name: 'summarize_checks',
  description: 'Group supplied GitHub check runs for one commit by outcome. Does not fetch checks or assess mergeability.',
  inputSchema: {
    type: 'object', required: ['checks'], additionalProperties: false,
    properties: { checks: { type: 'array', minItems: 1, maxItems: 500, items: {
      type: 'object', required: ['name', 'status'], additionalProperties: false,
      properties: {
        name: { type: 'string', minLength: 1, maxLength: 200 },
        status: { type: 'string', enum: statuses },
        conclusion: { enum: [...conclusions, null] },
      },
    } } },
  },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
};

function analyze(args) {
  const checks = args?.checks;
  if (!Array.isArray(checks) || Object.keys(args).length !== 1 || !checks.length || checks.length > 500) throw new Error();
  const groups = { failed: [], pending: [], passed: [], skipped: [], neutral: [] };
  for (const check of checks) {
    const { name, status, conclusion } = check;
    if (Object.keys(check).some(k => !['name', 'status', 'conclusion'].includes(k)) ||
        typeof name !== 'string' || !name.trim() || name.length > 200 || !statuses.includes(status)) throw new Error();
    if (status !== 'completed') {
      if (conclusion != null) throw new Error();
      groups.pending.push({ name, status });
    } else {
      if (!conclusions.includes(conclusion)) throw new Error();
      if (conclusion === 'success') groups.passed.push(name);
      else if (['neutral', 'skipped'].includes(conclusion)) groups[conclusion].push(name);
      else groups.failed.push({ name, conclusion });
    }
  }
  return { total: checks.length, ...groups };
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
      capabilities: { tools: {} }, serverInfo: { name: 'github-checks', version: '0.2.1' }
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
