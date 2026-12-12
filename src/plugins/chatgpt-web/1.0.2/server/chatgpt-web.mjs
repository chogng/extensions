#!/usr/bin/env node
import { project } from './provider.mjs';

const protocolVersions = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const tool = {
  name: 'chat_provider',
  description: 'Map chat catalog, model, conversation and reply metadata for the native chat client.',
  inputSchema: {
    type: 'object',
    required: ['version', 'operation', 'data'],
    properties: {
      version: { type: 'integer', enum: [1] },
      operation: { type: 'string', enum: ['describe', 'models', 'catalog', 'history', 'reply'] },
      data: { type: 'object' }
    },
    additionalProperties: false
  },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
  _meta: { ui: { visibility: ['app'] } }
};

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
      capabilities: { tools: {} }, serverInfo: { name: 'chatgpt-web', version: '1.0.0' }
    } });
  }
  if (method === 'ping') return respond(id, { result: {} });
  if (!ready) return error(id, -32600, 'Initialize the server first');
  if (method === 'tools/list') return respond(id, { result: { tools: [tool] } });
  if (method !== 'tools/call') return error(id, -32601, 'Method not found');
  if (params?.name !== tool.name) return error(id, -32602, 'Unknown tool');
  try {
    const result = project(params.arguments);
    return respond(id, { result: { content: [{ type: 'text', text: JSON.stringify(result) }] } });
  } catch {
    return respond(id, { result: { isError: true, content: [{ type: 'text', text: 'Invalid chat projection' }] } });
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
