import { existsSync, readFileSync, readdirSync } from 'node:fs';

const read = url => JSON.parse(readFileSync(url));

export function release(name, version) {
  const root = new URL('../src/plugins/' + name + '/' + version + '/', import.meta.url);
  const path = new URL('plugin.json', root);
  if (!existsSync(path)) return read(new URL('../catalog/plugins/' + name + '/' + version + '.json', import.meta.url));
  const plugin = read(path);
  const ash = plugin.extensions?.['io.github.chogng.ash'];
  const listing = plugin.id ? {
    ...plugin, ...read(new URL('../policy/plugin-owners.json', import.meta.url))[plugin.id],
    displayName: plugin.name, packageType: plugin.type, uiTargets: plugin.supported_windows,
  } : plugin.extensions?.['io.github.chogng.extensions'] ?? {
    ...ash, ...read(new URL('../policy/plugin-owners.json', import.meta.url))[plugin.name],
    packageType: 'plugin', uiTargets: ash?.supported_windows,
  };
  listing.displayName = plugin.displayName ?? listing.displayName ?? plugin.name;
  const capabilities = [...(listing.capabilities ?? [])];
  const skills = new URL('skills/', root);
  if (existsSync(skills)) {
    for (const id of readdirSync(skills).sort()) {
      if (existsSync(new URL(id + '/SKILL.md', skills))) capabilities.push({ kind: 'skill', id, path: 'skills/' + id });
    }
  }
  const config = new URL('mcp.json', root);
  const sources = ash?.servers ?? plugin.servers ?? (plugin.command || plugin.urlType === 'mcp' || plugin.mcp_command || plugin.mcp_url ? { [plugin.mcp_id ?? plugin.id]: plugin } : {});
  const servers = existsSync(config) ? read(config).mcpServers : {};
  for (const [id, source] of Object.entries(sources)) {
    if (source.urlType === 'api' && !source.command) continue;
    if (source.connector || source.auth) {
      const key = source.connector?.id ?? id;
      capabilities.push({ kind: 'connector', id: key, declaration: {
        schemaVersion: 1, id: key, mcpServer: id, displayName: source.connector?.name ?? source.name ?? plugin.name, authentication: source.auth ?? 'none',
      } });
    }
    if (ash?.servers) continue;
    const url = source.urlType === 'mcp' ? source.url : source.mcp_url;
    servers[id] = url ? { type: 'streamable-http', url }
      : { type: 'stdio', command: source.command ?? source.mcp_command, args: source.args ?? source.mcp_args ?? [] };
  }
  for (const [id, server] of Object.entries(servers)) {
    capabilities.push({ kind: 'mcp', id, path: 'mcp.json', server: { args: [], ...server, runtime: sources[id]?.runtime ?? sources[id]?.mcp_runtimes ?? listing.mcp_runtimes ?? listing.mcpRuntimes?.[id] } });
  }
  return { ...listing, id: listing.publisher + '/' + (plugin.id ?? plugin.name), version: plugin.version, capabilities };
}
