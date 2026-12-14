#!/usr/bin/env node
import { archive, archiveTool } from './archive.mjs';

const online = process.argv[2] === '--live' ? await import('./live.mjs') : undefined;
const search = process.argv[2] === '--search' ? await import('./search.mjs') : undefined;
const tool = search?.searchTool ?? online?.liveTool ?? archiveTool;
const run = search?.search ?? online?.live ?? archive;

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
      capabilities: { tools: {} }, serverInfo: { name: 'chatgpt-web', version: '1.2.1' }
    } });
  }
  if (method === 'ping') return respond(id, { result: {} });
  if (!ready) return error(id, -32600, 'Initialize the server first');
  if (method === 'tools/list') return respond(id, { result: { tools: [tool] } });
  if (method !== 'tools/call') return error(id, -32601, 'Method not found');
  if (params?.name !== tool.name) return error(id, -32602, 'Unknown tool');
  try {
    const result = run(params.arguments);
    return respond(id, { result: { content: [{ type: 'text', text: JSON.stringify(result) }] } });
  } catch {
    return respond(id, { result: { isError: true, content: [{ type: 'text', text: 'Chat request failed' }] } });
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
