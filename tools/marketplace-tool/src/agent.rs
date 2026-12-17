//! Project Agent Plugins sources onto the signed registry metadata contract.
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use serde::Deserialize;
use serde::Serialize;
use serde_json::Value;

use crate::mcp_runtime::RuntimeLock;
use crate::model::Capability;
use crate::model::CapabilityKind;
use crate::model::Description;
use crate::model::LanguageDeclaration;
use crate::model::LocalizationDeclaration;
use crate::model::McpPermission;
use crate::model::PackageId;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageSource;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::UiTarget;
use crate::model::UpstreamReference;
use crate::package::McpDefinition;

pub(crate) const SCHEMA: &str = "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json";
pub(crate) const MCP_SCHEMA: &str = "https://agent-plugins.org/schemas/1.1.0/mcp.schema.json";
pub(crate) const NAMESPACE: &str = "io.github.chogng.extensions";

// Only exact pre-migration inputs can reproduce an immutable archive. This
// index cannot enable a previous schema for a new package or version.
fn archived_manifest(bytes: &[u8]) -> bool {
    use sha2::{Digest, Sha256};
    let hash = format!("{:x}", Sha256::digest(bytes));
    ARCHIVES
        .lines()
        .any(|line| line.split_whitespace().skip(1).take(2).any(|s| s == hash))
}
pub(crate) const ARCHIVES: &str = include_str!("../../../policy/agent-plugins-archive.sha256");
const ARCHIVED_SCHEMA: &str = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json";
const ARCHIVED_MCP: &str = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json";

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Listing {
    publisher: String,
    package_type: PackageType,
    source: PackageSource,
    display_name: String,
    updated_at: Option<String>,
    #[serde(default)]
    translations: BTreeMap<String, String>,
    overview: Option<BTreeMap<String, String>>,
    show_download_count: Option<bool>,
    icon: Option<PackagePath>,
    ui_targets: Option<Vec<UiTarget>>,
    upstream: Option<UpstreamReference>,
    #[serde(default)]
    capabilities: Vec<Capability>,
    #[serde(default)]
    languages: Vec<LanguageDeclaration>,
    #[serde(default)]
    localizations: Vec<LocalizationDeclaration>,
    #[serde(default)]
    mcp_runtimes: BTreeMap<String, RuntimeLock>,
    #[serde(rename = "mcp_runtimes")]
    single_runtime: Option<RuntimeLock>,
    #[serde(rename = "api_url")]
    api_url: Option<String>,
    tools: Option<Vec<String>>,
    #[serde(default)]
    mcp_previews: BTreeMap<String, crate::model::McpPreview>,
}

mod source;
pub(crate) use source::{check_new_source, compile_source, compile_with_owners};

fn valid_extensions(value: &Value) -> bool {
    value.as_object().is_some_and(|map| {
        map.iter().all(|(key, data)| {
            key.contains('.')
                && key.split('.').all(|part| {
                    !part.is_empty()
                        && !part.starts_with('-')
                        && !part.ends_with('-')
                        && part
                            .bytes()
                            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
                })
                && data.is_object()
        })
    })
}

fn object(bytes: &[u8]) -> Result<(Value, Option<Vec<u8>>, bool), String> {
    let mut compiled = compile_source(bytes, None)?;
    let plugin = compiled
        .as_ref()
        .map_or(bytes, |files| files.plugin.as_slice());
    let mut value: Value = serde_json::from_slice(plugin).map_err(|e| e.to_string())?;
    if let Some(listing) = compiled.as_mut().and_then(|files| files.listing.take()) {
        value["extensions"][NAMESPACE] = listing;
    }
    if value["$schema"] != SCHEMA
        && !(value["$schema"] == ARCHIVED_SCHEMA && archived_manifest(bytes))
    {
        return Err(format!("expected $schema {SCHEMA}"));
    }
    let fields = value.as_object().ok_or("expected a plugin object")?;
    for (key, field) in fields {
        let valid = match key.as_str() {
            "$schema" | "displayName" | "privacyPolicyUrl" | "termsOfServiceUrl" => {
                field.is_string()
            }
            "name" | "version" | "description" | "homepage" | "repository" | "license" => {
                field.is_string()
            }
            "author" => field.as_object().is_some_and(|a| {
                a.iter()
                    .all(|(k, v)| matches!(k.as_str(), "name" | "email" | "url") && v.is_string())
            }),
            "keywords" => field
                .as_array()
                .is_some_and(|a| a.iter().all(Value::is_string)),
            "extensions" => valid_extensions(field),
            _ => false,
        };
        if !valid {
            return Err(format!("invalid plugin.json field '{key}'"));
        }
    }
    let generated = compiled.is_some();
    Ok((value, compiled.and_then(|files| files.mcp), generated))
}

pub(crate) fn parse(
    root: &Path,
    bytes: &[u8],
    release_date: impl FnOnce() -> Result<String, String>,
) -> Result<PackageManifest, String> {
    let (mut plugin, inline, generated) = object(bytes)?;
    let name = plugin["name"]
        .as_str()
        .filter(|s| s.len() <= 64)
        .ok_or("invalid plugin name")?
        .to_owned();
    let version = PackageVersion::new(
        plugin["version"]
            .as_str()
            .ok_or("version is required for publication")?,
    )?;
    let summary = plugin["description"]
        .as_str()
        .ok_or("description is required for publication")?
        .to_owned();
    let declared = servers(root, inline, &plugin)?;
    let ash = &plugin["extensions"]["io.github.chogng.ash"];
    let direct = !generated && plugin["extensions"].get(NAMESPACE).is_none();
    let mut registry = if direct {
        source::marketplace_listing(&name, ash, &declared)?
    } else {
        plugin
            .get_mut("extensions")
            .and_then(|ext| ext.get_mut(NAMESPACE))
            .filter(|value| value.is_object())
            .ok_or("missing registry extension")?
            .take()
    };
    if plugin["$schema"] == SCHEMA {
        let display = plugin["displayName"]
            .as_str()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or(&name);
        registry["displayName"] = Value::String(display.to_owned());
        if let Some(overview) = registry["overview"].as_str() {
            registry["overview"] = serde_json::json!({"en":overview});
        }
    }
    for (flat, named) in [("mcp_runtimes", "mcpRuntimes"), ("tools", "mcpPreviews")] {
        if let Some(value) = registry.get(flat)
            && (value.is_null() || registry.get(named).is_some())
        {
            return Err(format!("expected a non-null {flat} without {named}"));
        }
    }
    let mut listing: Listing = serde_json::from_value(registry)
        .map_err(|e| format!("invalid extensions.{NAMESPACE}: {e}"))?;
    if plugin["$schema"] == SCHEMA && root.join("assets/icon.svg").is_file() {
        listing.icon = Some(PackagePath::new("assets/icon.svg")?);
    }
    let id = PackageId::new(format!("{}/{name}", listing.publisher))?;
    let description = if listing.overview.is_some() || !listing.translations.is_empty() {
        if listing.translations.insert("en".into(), summary).is_some() {
            return Err("use description for the English summary".into());
        }
        Description::Localized(listing.translations)
    } else {
        Description::Plain(summary)
    };
    let mut capabilities = listing.capabilities;
    if capabilities.iter().any(|c| {
        matches!(c.kind, CapabilityKind::Skill | CapabilityKind::Mcp)
            || c.path.as_str() == "mcp.json"
    }) {
        return Err("skills and MCP servers are discovered from skills/ and mcp.json".into());
    }
    let skills = root.join("skills");
    if skills.try_exists().map_err(|e| e.to_string())? {
        if !skills
            .symlink_metadata()
            .map_err(|e| e.to_string())?
            .is_dir()
        {
            return Err("expected a skills directory".into());
        }
        let mut children = fs::read_dir(skills)
            .map_err(|e| e.to_string())?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())?;
        children.sort_by_key(|item| item.file_name());
        for child in children {
            if child.file_type().map_err(|e| e.to_string())?.is_dir()
                && child.path().join("SKILL.md").is_file()
            {
                let id = child
                    .file_name()
                    .into_string()
                    .map_err(|_| "invalid skill directory name")?;
                capabilities.push(Capability {
                    kind: CapabilityKind::Skill,
                    path: PackagePath::new(format!("skills/{id}"))?,
                    id,
                    runtime: None,
                });
            }
        }
    }
    let single_preview = listing.tools.is_some() || listing.api_url.is_some();
    if listing.single_runtime.is_some() || single_preview {
        if declared.len() != 1 {
            return Err("mcp_runtimes, api_url and tools require exactly one MCP server".into());
        }
        let (id, server) = declared.first_key_value().expect("one MCP server");
        if listing.single_runtime.is_some() && !matches!(server, Server::Stdio { .. }) {
            return Err("mcp_runtimes requires a single stdio server".into());
        }
        if single_preview {
            if !listing.mcp_previews.is_empty() {
                return Err("use api_url and tools or per-server mcpPreviews".into());
            }
            listing.mcp_previews.insert(
                id.clone(),
                crate::model::McpPreview {
                    api_url: listing.api_url,
                    tools: listing.tools.unwrap_or_default(),
                    ..Default::default()
                },
            );
        }
    }
    let extra = plugin["extensions"]["io.github.chogng.ash"]
        .get("permissions")
        .map(Vec::<McpPermission>::deserialize)
        .transpose()
        .map_err(|e| format!("invalid Ash permissions: {e}"))?
        .unwrap_or_default();
    for request in &extra {
        request.validate()?;
    }
    for (id, server) in declared {
        if let Server::Stdio { .. } = &server {
            if !extra.is_empty() {
                listing.mcp_previews.entry(id.clone()).or_default().requests = extra
                    .iter()
                    .filter(|r| !matches!(r, McpPermission::Process { .. }))
                    .cloned()
                    .collect();
            }
            listing.mcp_runtimes.remove(&id);
        }
        capabilities.push(Capability {
            kind: CapabilityKind::Mcp,
            id,
            path: PackagePath::new("mcp.json")?,
            runtime: None,
        });
    }
    if !listing.mcp_runtimes.is_empty() {
        return Err("mcpRuntimes requires a matching stdio server".into());
    }
    let manifest = PackageManifest {
        schema_version: 2,
        package_type: listing.package_type,
        source: listing.source,
        id,
        version,
        display_name: listing.display_name,
        description,
        developer: plugin["author"]["name"].as_str().map(str::to_owned),
        updated_at: if generated
            || direct
            || (plugin["$schema"] == SCHEMA
                && listing.package_type == PackageType::Plugin
                && listing.source == PackageSource::Official
                && listing.updated_at.is_none())
        {
            Some(release_date()?)
        } else {
            listing.updated_at
        },
        overview: listing.overview,
        mcp_previews: listing.mcp_previews,
        homepage: plugin["homepage"].as_str().map(str::to_owned),
        show_download_count: listing.show_download_count,
        legacy_license: None,
        icon: listing.icon,
        ui_targets: listing.ui_targets,
        upstream: listing.upstream,
        capabilities,
        languages: listing.languages,
        localizations: listing.localizations,
        consumers: Default::default(),
    };
    manifest.validate()?;
    Ok(manifest)
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Servers {
    #[serde(rename = "$schema")]
    schema: String,
    #[serde(rename = "mcpServers")]
    servers: BTreeMap<String, Server>,
}

#[derive(Deserialize, Serialize)]
#[serde(tag = "type", deny_unknown_fields)]
enum Server {
    #[serde(rename = "streamable-http")]
    Http {
        url: String,
        #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
        extensions: BTreeMap<String, Value>,
    },
    #[serde(rename = "stdio")]
    Stdio {
        command: String,
        #[serde(default)]
        args: Vec<String>,
        #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
        env: BTreeMap<String, String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cwd: Option<String>,
        #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
        extensions: BTreeMap<String, Value>,
    },
}

fn servers(
    root: &Path,
    inline: Option<Vec<u8>>,
    plugin: &Value,
) -> Result<BTreeMap<String, Server>, String> {
    let path = root.join("mcp.json");
    let bytes = match (inline, path.try_exists().map_err(|e| e.to_string())?) {
        (Some(_), true) => return Err("inline MCP and mcp.json cannot be combined".into()),
        (Some(bytes), false) => bytes,
        (None, true) => crate::validate::read_regular(&path, 65536)?,
        (None, false) => return Ok(BTreeMap::new()),
    };
    let document: Value =
        serde_json::from_slice(&bytes).map_err(|e| format!("invalid mcp.json: {e}"))?;
    if let Some(servers) = document["mcpServers"].as_object() {
        for server in servers.values() {
            if server.get("cwd").is_some_and(|v| !v.is_string())
                || server
                    .get("extensions")
                    .is_some_and(|v| !valid_extensions(v))
            {
                return Err("invalid MCP server cwd or extensions".into());
            }
        }
    }
    let config: Servers =
        serde_json::from_value(document).map_err(|e| format!("invalid mcp.json: {e}"))?;
    let expected = if plugin["$schema"] == ARCHIVED_SCHEMA {
        ARCHIVED_MCP
    } else {
        MCP_SCHEMA
    };
    if config.schema != expected {
        return Err("expected Agent Plugins 1.1.0 mcp.json with mcpServers".into());
    }
    Ok(config.servers)
}

pub(crate) fn definition(root: &Path, id: &str) -> Result<McpDefinition, String> {
    let (plugin, inline, _) = object(&crate::validate::read_regular(
        &root.join("plugin.json"),
        1024 * 1024,
    )?)?;
    match servers(root, inline, &plugin)?
        .remove(id)
        .ok_or("missing MCP server")?
    {
        Server::Http { url, .. } => {
            crate::model::validate_credential_free_https_url(&url, "MCP endpoint")?;
            Ok(McpDefinition::Http {
                schema_version: 1,
                url,
            })
        }
        Server::Stdio {
            command,
            args,
            env,
            cwd,
            ..
        } => {
            if args.len() > 128
                || args.iter().map(String::len).sum::<usize>() > 16 * 1024
                || args.iter().any(|arg| arg.contains(['\r', '\n', '\0']))
            {
                return Err("packaged stdio arguments exceed safe limits".into());
            }
            for (key, value) in env {
                let name = key.to_ascii_uppercase();
                if key.is_empty()
                    || key.contains(['=', '\0'])
                    || value.contains('\0')
                    || matches!(
                        name.as_str(),
                        "PLUGIN_ROOT"
                            | "PLUGIN_DATA"
                            | "NODE_OPTIONS"
                            | "NODE_PATH"
                            | "ELECTRON_RUN_AS_NODE"
                    )
                    || name.starts_with("LD_")
                    || name.starts_with("DYLD_")
                {
                    return Err("invalid or reserved MCP environment variable".into());
                }
            }
            if let Some(cwd) = cwd {
                let rooted = cwd.starts_with("./")
                    || ["${PLUGIN_ROOT}", "${PLUGIN_DATA}"].iter().any(|prefix| {
                        cwd.strip_prefix(prefix)
                            .is_some_and(|tail| tail.is_empty() || tail.starts_with('/'))
                    });
                if !rooted || cwd.contains(['\0', '\\']) || cwd.split('/').any(|part| part == "..")
                {
                    return Err("MCP cwd must stay under the plugin root or data directory".into());
                }
            }
            let command = PackagePath::new(
                command
                    .strip_prefix("./")
                    .ok_or("packaged stdio command must start with ./")?,
            )?;
            let listing = &plugin["extensions"][NAMESPACE];
            let runtime = listing
                .get("mcp_runtimes")
                .or_else(|| listing["mcpRuntimes"].get(id))
                .or_else(|| {
                    plugin["extensions"]["io.github.chogng.ash"]["servers"][id].get("runtime")
                })
                .map(|value| serde_json::from_value(value.clone()))
                .transpose()
                .map_err(|e| e.to_string())?;
            Ok(McpDefinition::Stdio {
                schema_version: 1,
                command,
                args,
                runtime,
            })
        }
    }
}
