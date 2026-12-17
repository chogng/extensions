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
use crate::model::PackageId;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageSource;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::UiTarget;
use crate::model::UpstreamReference;
use crate::package::McpDefinition;

pub(crate) const SCHEMA: &str = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json";
pub(crate) const MCP_SCHEMA: &str = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json";
pub(crate) const NAMESPACE: &str = "io.github.chogng.extensions";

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

fn object(bytes: &[u8]) -> Result<(Value, Option<Vec<u8>>, bool), String> {
    let compiled = compile_source(bytes, None)?;
    let plugin = compiled
        .as_ref()
        .map_or(bytes, |files| files.plugin.as_slice());
    let value: Value = serde_json::from_slice(plugin).map_err(|e| e.to_string())?;
    let fields = value.as_object().ok_or("expected a plugin object")?;
    for (key, field) in fields {
        let valid = match key.as_str() {
            "$schema" => field == SCHEMA,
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
            "extensions" => field.is_object(),
            _ => false,
        };
        if !valid {
            return Err(format!("invalid plugin.json field '{key}'"));
        }
    }
    if value["$schema"] != SCHEMA {
        return Err(format!("expected {SCHEMA}"));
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
    let registry = plugin
        .get_mut("extensions")
        .and_then(|ext| ext.get_mut(NAMESPACE))
        .filter(|value| value.is_object())
        .ok_or("missing registry extension")?;
    for (flat, named) in [("mcp_runtimes", "mcpRuntimes"), ("tools", "mcpPreviews")] {
        if let Some(value) = registry.get(flat)
            && (value.is_null() || registry.get(named).is_some())
        {
            return Err(format!("expected a non-null {flat} without {named}"));
        }
    }
    let mut listing: Listing = serde_json::from_value(registry.take())
        .map_err(|e| format!("invalid extensions.{NAMESPACE}: {e}"))?;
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
    let declared = servers(root, inline)?;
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
    for (id, server) in declared {
        if matches!(server, Server::Stdio { .. }) {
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
        updated_at: if generated {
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
    Http { url: String },
    #[serde(rename = "stdio")]
    Stdio {
        command: String,
        #[serde(default)]
        args: Vec<String>,
    },
}

fn servers(root: &Path, inline: Option<Vec<u8>>) -> Result<BTreeMap<String, Server>, String> {
    let path = root.join("mcp.json");
    let bytes = match (inline, path.try_exists().map_err(|e| e.to_string())?) {
        (Some(_), true) => return Err("inline MCP and mcp.json cannot be combined".into()),
        (Some(bytes), false) => bytes,
        (None, true) => crate::validate::read_regular(&path, 65536)?,
        (None, false) => return Ok(BTreeMap::new()),
    };
    let config: Servers =
        serde_json::from_slice(&bytes).map_err(|e| format!("invalid mcp.json: {e}"))?;
    if config.schema != MCP_SCHEMA || config.servers.is_empty() {
        return Err("expected Agent Plugins 1.0 mcp.json with mcpServers".into());
    }
    Ok(config.servers)
}

pub(crate) fn definition(root: &Path, id: &str) -> Result<McpDefinition, String> {
    let (plugin, inline, _) = object(&crate::validate::read_regular(
        &root.join("plugin.json"),
        1024 * 1024,
    )?)?;
    match servers(root, inline)?
        .remove(id)
        .ok_or("missing MCP server")?
    {
        Server::Http { url } => {
            crate::model::validate_credential_free_https_url(&url, "MCP endpoint")?;
            Ok(McpDefinition::Http {
                schema_version: 1,
                url,
            })
        }
        Server::Stdio { command, args } => {
            if args.iter().map(String::len).sum::<usize>() > 16 * 1024
                || args.iter().any(|arg| {
                    arg.contains(['\r', '\n', '\0'])
                        || arg.contains("${PLUGIN_ROOT}")
                        || arg.contains("${PLUGIN_DATA}")
                })
            {
                return Err("packaged stdio servers require fixed arguments within 16 KiB".into());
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
