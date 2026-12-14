// Import only user-selected, already exported JSON. No filesystem, account or network access.
const limit = 64 * 1024 * 1024;
const page = 128 * 1024;
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const label = value => typeof value === 'string' ? value.replaceAll('\0', '').trim().slice(0, 4096) : '';
function id(value) {
  if (typeof value !== 'string' || !value.trim() || value.length > 512 || value.includes('\0')) throw new Error();
  return value;
}

function transcript(conversation) {
  if (!record(conversation.mapping)) throw new Error();
  const mapping = conversation.mapping;
  if (!Object.keys(mapping).length) return [];
  const seen = new Set();
  const messages = [];
  // Follow the selected leaf to its root, ignoring detached branches and stopping at a cycle.
  let key = conversation.current_node;
  if (typeof key !== 'string' || !Object.hasOwn(mapping, key)) throw new Error();
  while (typeof key === 'string' && Object.hasOwn(mapping, key) && !seen.has(key)) {
    if (seen.size >= 16384) throw new Error();
    seen.add(key);
    const node = mapping[key];
    const message = node?.message;
    const role = message?.author?.role;
    if (['user', 'assistant'].includes(role) && !message.metadata?.is_visually_hidden_from_conversation
        && (!message.recipient || message.recipient === 'all')
        && ['text', 'multimodal_text'].includes(message.content?.content_type)
        && Array.isArray(message.content.parts)) {
      const text = message.content.parts.filter(part => typeof part === 'string').join('\n').replaceAll('\0', '');
      if (text.trim()) {
        if (text.length > 1048576 || messages.length >= 4096) throw new Error();
        messages.push({ id: id(key), role, text });
      }
    }
    key = node?.parent;
  }
  return messages.reverse();
}

// A cleared membership must take precedence over a stale nested project.
// Only project identifiers may be inferred from the general-purpose gizmo field.
function projectRef(conversation) {
  if (conversation.project_id === null) return undefined;
  const project = record(conversation.project) ? conversation.project : undefined;
  const gizmo = project?.gizmo?.gizmo ?? project?.gizmo ?? project;
  const reference = conversation.project_id ?? gizmo?.id
    ?? (typeof conversation.gizmo_id === 'string' && /^g-p-[A-Za-z0-9_-]{1,240}$/.test(conversation.gizmo_id)
      ? conversation.gizmo_id : undefined);
  if (reference === undefined) return undefined;
  const key = id(reference);
  const matches = gizmo?.id === undefined || gizmo.id === key;
  const title = matches && (label(gizmo?.display?.name) || label(gizmo?.name) || label(gizmo?.title));
  return { id: key, title: title || label(conversation.project_name) || key };
}

function timestamp(value) {
  const time = typeof value === 'number' ? value * 1000 : typeof value === 'string' ? Date.parse(value) : NaN;
  return time >= 0 && Number.isFinite(new Date(time).getTime()) ? Math.floor(time) : undefined;
}

export function convert(bytes) {
  const conversations = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  if (!Array.isArray(conversations) || !conversations.length || conversations.length > 4096) throw new Error();
  const projects = new Map();
  const projectTimes = new Map();
  const ids = new Set();
  const sessions = [];
  for (const conversation of conversations) {
    if (!record(conversation)) throw new Error();
    const key = id(conversation.conversation_id ?? conversation.id);
    if (ids.has(key)) throw new Error();
    ids.add(key);
    const messages = transcript(conversation);
    if (!messages.length) continue;
    const title = label(conversation.title) || label(messages[0].text).slice(0, 100) || key;
    const project = projectRef(conversation);
    const updatedAt = timestamp(conversation.update_time) ?? timestamp(conversation.updated_at)
      ?? timestamp(conversation.create_time) ?? timestamp(conversation.created_at);
    if (project) {
      const previous = projects.get(project.id);
      if (!previous || project.title !== project.id && (previous.title === project.id ||
          (updatedAt ?? -1) > (projectTimes.get(project.id) ?? -1))) {
        projects.set(project.id, project);
        projectTimes.set(project.id, updatedAt);
      }
    }
    // Never accept a navigation target supplied by the archive.
    const path = uuid.test(key) ? '/c/' + key : undefined;
    sessions.push({ id: key, title, projectId: project?.id, updatedAt, path, messages });
  }
  if (!sessions.length || projects.size > 1024) throw new Error();
  const output = Buffer.from(JSON.stringify({ sessions, projects: [...projects.values()] }));
  if (output.length > limit) throw new Error();
  return output;
}

export const archiveTool = {
  name: 'chat_archive',
  description: 'Open ChatGPT and convert exported conversation JSON into a local, read-only chat archive.',
  inputSchema: {
    type: 'object', required: ['action'],
    properties: {
      action: { type: 'string', enum: ['describe', 'append', 'read', 'discard'] },
      transferId: { type: 'string', maxLength: 36 },
      index: { type: 'integer', minimum: 0, maximum: 511 },
      data: { type: 'string', maxLength: 174764 },
      final: { type: 'boolean' }
    },
    additionalProperties: false
  },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
  _meta: { ui: { visibility: ['app'] } }
};

// One bounded transfer per process. A random ID isolates callers sharing the same
// package. Drop aborted imports even when the client is closed without a final RPC.
let current;
function discard() {
  clearTimeout(current?.timer);
  current = undefined;
}
function touch() {
  clearTimeout(current.timer);
  current.timer = setTimeout(discard, 120000).unref();
}

export function archive(request) {
  if (!record(request)) throw new Error();
  const { action, transferId, index, data, final } = request;
  const size = Object.keys(request).length;
  if (action === 'describe' && size === 1) return { version: 1, homepage: 'https://chatgpt.com/' };
  if (typeof transferId !== 'string' || !uuid.test(transferId)) throw new Error();
  if (action === 'discard' && size === 2) {
    if (current?.id === transferId) discard();
    return {};
  }
  if (!Number.isInteger(index) || index < 0 || index >= limit / page) throw new Error();
  if (action === 'append' && index === 0 && !current) current = { id: transferId, input: [] };
  if (current?.id !== transferId) throw new Error();
  try {
    if (action === 'append' && size === 5 && index === current.input?.length &&
        typeof final === 'boolean' && typeof data === 'string' && data.length <= 174764) {
      const bytes = Buffer.from(data, 'base64');
      if (!bytes.length || bytes.length > page || (!final && bytes.length !== page) || bytes.toString('base64') !== data) throw new Error();
      current.input.push(bytes);
      touch();
      if (!final) return { next: index + 1 };
      const input = Buffer.concat(current.input);
      current.input = undefined;
      current.output = convert(input);
      current.next = 0;
      return { bytes: current.output.length };
    }
    if (action === 'read' && size === 3 && current.output && current.next === index) {
      const end = (index + 1) * page;
      const result = current.output.subarray(index * page, end).toString('base64');
      if (end >= current.output.length) discard();
      else { current.next++; touch(); }
      return { data: result };
    }
    throw new Error();
  } catch (error) {
    discard();
    throw error;
  }
}
