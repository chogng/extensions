import { closeSync, fstatSync, openSync, readSync, statSync } from 'node:fs';
import { isAbsolute, basename } from 'node:path';
import { convert } from './archive.mjs';

const properties = {
  path: { type: 'string', maxLength: 4096, description: 'Absolute local path to the selected conversations.json or numbered export.' },
  query: { type: 'string', minLength: 1, maxLength: 128 },
  role: { type: 'string', enum: ['user', 'assistant'] },
  start: { type: 'integer', minimum: 1 },
};
export const searchTool = {
  name: 'search_export',
  description: 'Search visible current-branch messages in a user-selected ChatGPT export by case-sensitive substring. Returns up to 20 excerpts. Use next_start as start.',
  inputSchema: { type: 'object', properties, required: ['path', 'query'], additionalProperties: false },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
};

function readExport(path) {
  if (typeof path !== 'string' || path.length > 4096 || !isAbsolute(path) ||
      /^[\\/]{2}/.test(path) || !/^conversations(?:[-_]\d+)?\.json$/i.test(basename(path)) ||
      !statSync(path).isFile()) throw new Error();
  const fd = openSync(path, 'r');
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > 64 * 1024 * 1024) throw new Error();
    const bytes = Buffer.alloc(stat.size);
    for (let offset = 0; offset < bytes.length;) {
      const n = readSync(fd, bytes, offset, bytes.length - offset, null);
      if (!n) throw new Error();
      offset += n;
    }
    return JSON.parse(convert(bytes).toString());
  } finally {
    closeSync(fd);
  }
}

export function search(args) {
  const { path, query, role, start = 1 } = args;
  if (Object.keys(args).some(key => !Object.hasOwn(properties, key)) ||
      typeof query !== 'string' || !query.trim() || query.length > 128 ||
      (role !== undefined && !['user', 'assistant'].includes(role)) ||
      !Number.isSafeInteger(start) || start < 1) throw new Error();
  const matches = [];
  let count = 0;
  for (const session of readExport(path).sessions) {
    for (const message of session.messages) {
      if (role && role !== message.role) continue;
      const index = message.text.indexOf(query);
      if (index < 0 || ++count < start) continue;
      if (matches.length === 20) return { matches, next_start: count };
      matches.push({
        conversation: session.id, title: session.title.slice(0, 160),
        message: message.id, role: message.role,
        excerpt: message.text.slice(Math.max(0, index - 80), index + query.length + 80),
      });
    }
  }
  return { matches, next_start: null };
}
