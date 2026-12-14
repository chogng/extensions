import { existsSync, readFileSync, readdirSync } from 'node:fs';

const read = url => JSON.parse(readFileSync(url));

export function release(name, version) {
  const root = new URL('../src/plugins/' + name + '/' + version + '/', import.meta.url);
  const path = new URL('plugin.json', root);
  if (!existsSync(path)) return read(new URL('../catalog/plugins/' + name + '/' + version + '.json', import.meta.url));
  const plugin = read(path);
  const listing = plugin.extensions['io.github.chogng.extensions'];
  const capabilities = [...(listing.capabilities ?? [])];
  const skills = new URL('skills/', root);
  if (existsSync(skills)) {
    for (const id of readdirSync(skills).sort()) {
      if (existsSync(new URL(id + '/SKILL.md', skills))) capabilities.push({ kind: 'skill', id, path: 'skills/' + id });
    }
  }
  const config = new URL('mcp.json', root);
  if (existsSync(config)) {
    for (const [id, server] of Object.entries(read(config).mcpServers)) {
      capabilities.push({ kind: 'mcp', id, path: 'mcp.json', server: { args: [], ...server, runtime: listing.mcpRuntimes?.[id] } });
    }
  }
  return { ...listing, id: listing.publisher + '/' + plugin.name, version: plugin.version, capabilities };
}
