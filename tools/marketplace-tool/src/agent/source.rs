//! Author-facing plugin.json. Archive and signature creation use the same projection.
use std::collections::BTreeMap;

use serde::Deserialize;
use serde_json::{Value, json};

use super::{MCP_SCHEMA, NAMESPACE, SCHEMA, Server, Servers};
use crate::mcp_runtime::RuntimeLock;
use crate::model::{
    Capability, CapabilityKind, LanguageDeclaration, LocalizationDeclaration, PackagePath,
    PackageSource, PackageType, UiTarget,
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PluginOwner {
    publisher: String,
    source: PackageSource,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PluginSource {
    id: String,
    name: String,
    version: String,
    author: Option<String>,
    license: Option<String>,
    homepage: Option<String>,
    r#type: PackageType,
    supported_windows: Vec<UiTarget>,
    icon: Option<PackagePath>,
    summary: BTreeMap<String, String>,
    description: BTreeMap<String, String>,
    show_download_count: Option<bool>,
    #[serde(default)]
    permissions: Vec<serde_json::Map<String, Value>>,
    #[serde(default)]
    capabilities: Vec<Capability>,
    #[serde(default)]
    languages: Vec<LanguageDeclaration>,
    #[serde(default)]
    localizations: Vec<LocalizationDeclaration>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ServerSource {
    api_url: Option<String>,
    mcp_url: Option<String>,
    mcp_command: Option<String>,
    mcp_args: Option<Vec<String>>,
    mcp_runtimes: Option<RuntimeLock>,
    auth: Option<Auth>,
    connector: Option<Connector>,
    tools: Option<Vec<String>>,
    #[serde(default)]
    label: BTreeMap<String, String>,
    #[serde(default)]
    description: BTreeMap<String, String>,
}

#[derive(Deserialize)]
enum Auth {
    #[serde(rename = "oauth")]
    OAuth,
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Connector {
    id: Option<String>,
    name: Option<String>,
    description: Option<String>,
}

pub(crate) struct CompiledSource {
    pub(crate) plugin: Vec<u8>,
    pub(crate) mcp: Option<Vec<u8>>,
    pub(crate) connectors: BTreeMap<PackagePath, Vec<u8>>,
}

// Published source maps must keep compiling to byte-identical archives.
fn normalize_copy(value: &mut Value, fields: &[&str]) {
    for key in fields {
        if let Some(text @ Value::String(_)) = value.get_mut(*key) {
            *text = json!({"en": text.take()});
        }
    }
}

pub(crate) fn check_new_source(bytes: &[u8]) -> Result<(), String> {
    let source: Value = serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
    if source.get("id").is_none() {
        // Imported Agent Plugin manifests already use a plain English description.
        let listing = &source["extensions"][NAMESPACE];
        if listing.get("translations").is_some() || listing.get("overview").is_some() {
            return Err("new listings must use English strings in the plugin source".into());
        }
        return Ok(());
    }
    for key in ["summary", "description"] {
        if !source[key].is_string() {
            return Err(format!("{key} must be an English string"));
        }
    }
    if let Some(servers) = source["servers"].as_object() {
        for server in servers.values() {
            for key in ["label", "description"] {
                if server.get(key).is_some_and(|v| !v.is_string()) {
                    return Err(format!("server {key} must be an English string"));
                }
            }
        }
    }
    Ok(())
}

fn server_source(mut value: Value) -> Result<ServerSource, String> {
    for key in [
        "mcp_command",
        "mcp_args",
        "mcp_runtimes",
        "tools",
        "connector",
    ] {
        if value.get(key).is_some_and(Value::is_null) {
            return Err(format!("omit {key} when unused"));
        }
    }
    normalize_copy(&mut value, &["label", "description"]);
    serde_json::from_value(value).map_err(|e| format!("invalid server source: {e}"))
}

fn take_servers(value: &mut Value) -> Result<(bool, BTreeMap<String, ServerSource>), String> {
    let fields = value.as_object_mut().ok_or("expected a plugin object")?;
    let mut single = serde_json::Map::new();
    for field in [
        "api_url",
        "mcp_url",
        "mcp_command",
        "mcp_args",
        "mcp_runtimes",
        "tools",
        "auth",
        "connector",
    ] {
        if let Some(v) = fields.remove(field) {
            single.insert(field.into(), v);
        }
    }
    let id = fields.remove("mcp_id");
    if let Some(servers) = fields.remove("servers") {
        if !single.is_empty() || id.is_some() {
            return Err("servers cannot be combined with top-level MCP fields".into());
        }
        let servers: BTreeMap<String, Value> =
            serde_json::from_value(servers).map_err(|e| e.to_string())?;
        if servers.is_empty() {
            return Err("servers must not be empty".into());
        }
        return Ok((
            false,
            servers
                .into_iter()
                .map(|(k, v)| Ok((k, server_source(v)?)))
                .collect::<Result<_, String>>()?,
        ));
    }
    if single.is_empty() && id.is_none() {
        return Ok((true, BTreeMap::new()));
    }
    let id = id
        .as_ref()
        .unwrap_or(&fields["id"])
        .as_str()
        .ok_or("invalid mcp_id")?
        .to_owned();
    Ok((
        true,
        BTreeMap::from([(id, server_source(Value::Object(single))?)]),
    ))
}

pub(crate) fn compile_source(
    bytes: &[u8],
    updated_at: Option<&str>,
) -> Result<Option<CompiledSource>, String> {
    compile_with_owners(
        bytes,
        updated_at,
        include_str!("../../../../policy/plugin-owners.json"),
    )
}

pub(crate) fn compile_with_owners(
    bytes: &[u8],
    updated_at: Option<&str>,
    owners_json: &str,
) -> Result<Option<CompiledSource>, String> {
    let mut value: Value = serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
    if value.get("$schema").is_some() || value.get("id").is_none() {
        return Ok(None);
    }
    normalize_copy(&mut value, &["summary", "description"]);
    let (single, sources) = take_servers(&mut value)?;
    let mut plugin: PluginSource =
        serde_json::from_value(value).map_err(|e| format!("invalid plugin source: {e}"))?;
    if plugin.r#type != PackageType::Plugin {
        return Err("flat manifests require type plugin".into());
    }
    let owners: BTreeMap<String, PluginOwner> =
        serde_json::from_str(owners_json).map_err(|e| format!("invalid plugin owners: {e}"))?;
    let PluginOwner { publisher, source } = owners
        .get(&plugin.id)
        .ok_or("no registered publisher for plugin id")?;
    let summary = plugin
        .summary
        .remove("en")
        .ok_or("summary.en is required")?;
    let mut listing = json!({
        "publisher": publisher, "packageType": plugin.r#type, "source": source,
        "displayName": plugin.name, "updatedAt": updated_at,
        "uiTargets": plugin.supported_windows, "translations": plugin.summary,
        "overview": plugin.description,
    });
    if let Some(icon) = plugin.icon {
        listing["icon"] = json!(icon);
    }
    if let Some(show) = plugin.show_download_count {
        listing["showDownloadCount"] = json!(show);
    }
    if !plugin.languages.is_empty() {
        listing["languages"] = json!(plugin.languages);
    }
    if !plugin.localizations.is_empty() {
        listing["localizations"] = json!(plugin.localizations);
    }
    let mut ash = json!({
        "id": format!("{publisher}/{}", plugin.id), "displayName": plugin.name,
        "uiTargets": plugin.supported_windows, "permissions": plugin.permissions,
    });
    let mut servers = BTreeMap::new();
    let mut connectors = BTreeMap::new();
    let mut contributions = Vec::new();
    let mut slots = Vec::new();
    let mut capabilities = plugin.capabilities;
    for (id, source) in sources {
        let server = match (source.mcp_url, source.mcp_command, source.mcp_args) {
            (None, Some(command), args) if source.auth.is_none() => Server::Stdio {
                command,
                args: args.unwrap_or_default(),
            },
            (Some(url), None, None) if source.mcp_runtimes.is_none() => {
                crate::model::validate_credential_free_https_url(&url, "MCP endpoint")?;
                Server::Http { url }
            }
            _ => {
                return Err(format!(
                    "server '{id}' needs either an HTTPS mcp_url or a local mcp_command. Only HTTPS supports OAuth"
                ));
            }
        };
        if let Some(runtime) = source.mcp_runtimes {
            if single {
                listing["mcp_runtimes"] = json!(runtime);
            } else {
                listing["mcpRuntimes"][&id] = json!(runtime);
            }
        }
        if single {
            if let Some(url) = source.api_url {
                listing["api_url"] = json!(url);
            }
            if let Some(tools) = source.tools {
                listing["tools"] = json!(tools);
            }
        } else {
            listing["mcpPreviews"][&id] = json!(crate::model::McpPreview {
                api_url: source.api_url,
                tools: source.tools.unwrap_or_default(),
                label: source.label,
                description: source.description,
                ..Default::default()
            });
        }
        if source.auth.is_some() || source.connector.is_some() {
            let config = source.connector.unwrap_or_default();
            let key = config.id.as_deref().unwrap_or(&id);
            let name = config.name.as_ref().unwrap_or(&plugin.name);
            if !crate::model::valid_developer_name(name) || key.contains('/') {
                return Err("invalid connector name or id".into());
            }
            let path = PackagePath::new(format!("connectors/{key}.json"))?;
            let oauth = source.auth.is_some();
            let mut connector = json!({
                "schemaVersion": 1,
                "id": key,
                "displayName": name,
                "authentication": if oauth { "oauth" } else { "none" },
                "mcpServer": id
            });
            if let Some(text) = &config.description {
                connector["description"] = json!(text);
            }
            let bytes = serde_json::to_vec(&connector).map_err(|e| e.to_string())?;
            if bytes.len() > 65536 || connectors.insert(path.clone(), bytes).is_some() {
                return Err("duplicate or oversized connector".into());
            }
            capabilities.push(Capability {
                kind: CapabilityKind::Connector,
                id: key.to_owned(),
                path,
                runtime: None,
            });
            contributions.push(json!({
                "id": key,
                "displayName": name,
                "description": config.description.as_ref().unwrap_or(name),
                "mcpServer": id
            }));
            if oauth {
                slots.push(json!({
                    "name": key,
                    "kind": "secretText",
                    "requiredFor": [format!("connector:{key}"), format!("mcp:{id}")]
                }));
            }
        }
        servers.insert(id, server);
    }
    if !contributions.is_empty() {
        ash["contributions"] = json!({"connectors":contributions});
    }
    if !slots.is_empty() {
        ash["credentialSlots"] = json!(slots);
    }
    if !capabilities.is_empty() {
        listing["capabilities"] = json!(capabilities);
    }
    let mcp = if servers.is_empty() {
        None
    } else {
        let config = Servers {
            schema: MCP_SCHEMA.into(),
            servers,
        };
        let mut bytes = serde_json::to_vec_pretty(&config).map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        if bytes.len() > 65536 {
            return Err("generated mcp.json exceeds 64 KiB".into());
        }
        Some(bytes)
    };
    let mut manifest = json!({
        "$schema":SCHEMA, "name":plugin.id, "version":plugin.version, "description":summary,
        "extensions":{(NAMESPACE): listing, "io.github.chogng.ash":ash}
    });
    if let Some(author) = plugin.author {
        manifest["author"] = json!({"name":author});
    }
    if let Some(license) = plugin.license {
        manifest["license"] = json!(license);
    }
    if let Some(homepage) = plugin.homepage {
        manifest["homepage"] = json!(homepage);
    }
    let bytes = serde_json::to_vec(&manifest).map_err(|e| e.to_string())?;
    if bytes.len() > 1024 * 1024 {
        return Err("compiled plugin.json exceeds 1 MiB".into());
    }
    Ok(Some(CompiledSource {
        plugin: bytes,
        mcp,
        connectors,
    }))
}
