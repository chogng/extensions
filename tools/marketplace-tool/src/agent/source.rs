//! Author-facing plugin.json. Archive and signature creation use the same projection.
use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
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
    name: Option<String>,
    #[serde(alias = "command")]
    mcp_command: Option<String>,
    #[serde(alias = "args")]
    mcp_args: Option<Vec<String>>,
    #[serde(alias = "runtime")]
    mcp_runtimes: Option<RuntimeLock>,
    auth: Option<Auth>,
    connector: Option<Connector>,
    tools: Option<Vec<String>>,
    #[serde(default)]
    label: BTreeMap<String, String>,
    #[serde(default)]
    description: BTreeMap<String, String>,
}

#[derive(Deserialize, Serialize)]
enum Auth {
    #[serde(rename = "oauth")]
    OAuth,
    #[serde(rename = "github")]
    GitHub,
}

#[derive(Default, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Connector {
    #[serde(skip_serializing_if = "Option::is_none")]
    id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    description: Option<String>,
}

#[derive(Serialize)]
struct PublishedManifest {
    #[serde(rename = "$schema")]
    schema: &'static str,
    name: String,
    #[serde(rename = "displayName", skip_serializing_if = "Option::is_none")]
    display_name: Option<String>,
    version: String,
    description: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    author: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    license: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    homepage: Option<String>,
    extensions: Value,
}

impl ServerSource {
    // Connection transports belong exclusively to mcp.json.
    fn settings(&self, plugin_name: &str) -> Result<Value, String> {
        let name = self
            .name
            .as_deref()
            .or_else(|| self.label.get("en").map(String::as_str))
            .unwrap_or(plugin_name);
        if !crate::model::valid_developer_name(name) {
            return Err("invalid server name".into());
        }
        let mut settings = json!({"name":name});
        if let Some(url) = &self.api_url {
            settings["url"] = json!(url);
            settings["urlType"] = json!("api");
        }
        if let Some(tools) = &self.tools
            && !tools.is_empty()
        {
            settings["tools"] = json!(tools);
        }
        if let Some(runtime) = &self.mcp_runtimes {
            let mut lock = json!(runtime);
            if lock["dependencySource"] == "registry" {
                lock.as_object_mut()
                    .expect("runtime lock object")
                    .remove("dependencySource");
            }
            settings["runtime"] = lock;
        }
        if let Some(auth) = &self.auth {
            settings["auth"] = json!(auth);
        }
        if let Some(config) = &self.connector {
            settings["connector"] = json!(config);
        }
        Ok(settings)
    }
}

pub(crate) struct CompiledSource {
    pub(crate) plugin: Vec<u8>,
    // New archives carry only portable and Ash settings. The registry signs this separately.
    pub(crate) listing: Option<Value>,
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
    if source["$schema"] != SCHEMA || source.get("id").is_some() {
        return Err(format!("new releases require $schema {SCHEMA}"));
    }
    for field in ["description", "displayName"] {
        if source.get(field).is_some_and(|v| !v.is_string()) {
            return Err(format!("{field} must be an English string"));
        }
    }
    let listing = &source["extensions"][NAMESPACE];
    if listing.get("translations").is_some()
        || listing.get("overview").is_some_and(|v| !v.is_string())
    {
        return Err("new listings must use English strings in the plugin source".into());
    }
    Ok(())
}

// Preserve the wire projection of archived releases. In a new declaration
// only an MCP URL is a transport. A local process may describe a REST API.
const SERVICE_FIELDS: &[&str] = &["url", "urlType", "command", "args", "runtime"];
const LEGACY_FIELDS: &[&str] = &[
    "api_url",
    "mcp_url",
    "mcp_command",
    "mcp_args",
    "mcp_runtimes",
];

fn server_source(mut value: Value) -> Result<ServerSource, String> {
    let fields = value.as_object_mut().ok_or("expected a server object")?;
    if SERVICE_FIELDS.iter().any(|k| fields.contains_key(*k)) {
        if LEGACY_FIELDS.iter().any(|k| fields.contains_key(*k)) {
            return Err("cannot combine legacy and unified server fields".into());
        }
        match (fields.remove("url"), fields.remove("urlType")) {
            (Some(Value::String(url)), Some(Value::String(kind))) => {
                crate::model::validate_display_url(&url, "server URL")?;
                let key = match kind.as_str() {
                    "api" => "api_url",
                    "mcp" => "mcp_url",
                    _ => return Err("urlType must be api or mcp".into()),
                };
                fields.insert(key.into(), Value::String(url));
            }
            (None, None) => (),
            _ => return Err("url and urlType must be specified together".into()),
        }
        if let Some(runtime) = fields.get_mut("runtime").and_then(Value::as_object_mut) {
            runtime.entry("dependencies").or_insert_with(|| json!([]));
        }
    }
    if fields.contains_key("name") && fields.contains_key("label") {
        return Err("use a single server name".into());
    }
    for key in [
        "name",
        "command",
        "args",
        "runtime",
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
    for &field in SERVICE_FIELDS
        .iter()
        .chain(LEGACY_FIELDS)
        .chain(["tools", "auth", "connector"].iter())
    {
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

// Index a standard package without generating or rewriting either manifest.
pub(super) fn marketplace_listing(
    name: &str,
    ash: &Value,
    transports: &BTreeMap<String, Server>,
) -> Result<Value, String> {
    let owners: BTreeMap<String, PluginOwner> =
        serde_json::from_str(include_str!("../../../../policy/plugin-owners.json"))
            .map_err(|e| e.to_string())?;
    let owner = owners
        .get(name)
        .ok_or("no registered publisher for plugin id")?;
    if ash.get("id").is_some() && ash["id"] != format!("{}/{name}", owner.publisher) {
        return Err("plugin id does not match registered publisher".into());
    }
    if ash.get("supported_windows").is_some_and(|v| !v.is_array()) || ash.get("uiTargets").is_some()
    {
        return Err("declare windows with supported_windows".into());
    }
    let empty = serde_json::Map::new();
    let settings = match ash.get("servers") {
        None => &empty,
        Some(value) => value
            .as_object()
            .filter(|m| !m.is_empty() && m.len() == transports.len())
            .ok_or("server settings must match mcp.json")?,
    };
    let mut previews = BTreeMap::new();
    let mut capabilities = Vec::new();
    for (id, entry) in settings {
        let transport = transports.get(id).ok_or("missing MCP transport")?;
        if !entry.as_object().is_some_and(|map| {
            map.keys().all(|key| {
                matches!(
                    key.as_str(),
                    "name" | "url" | "urlType" | "auth" | "runtime" | "tools" | "connector"
                )
            })
        }) {
            return Err("transport must be declared only in mcp.json".into());
        }
        let server = server_source(entry.clone())?;
        let label = server
            .name
            .filter(|s| crate::model::valid_developer_name(s))
            .ok_or("invalid server name")?;
        if server.mcp_url.is_some()
            || matches!(server.auth, Some(Auth::GitHub))
            || (matches!(transport, Server::Http { .. })
                && (server.api_url.is_some() || server.mcp_runtimes.is_some()))
            || (matches!(transport, Server::Stdio { .. }) && server.auth.is_some())
        {
            return Err(format!("invalid settings for server {id}"));
        }
        if server.auth.is_some() || server.connector.is_some() {
            let config = server.connector.unwrap_or_default();
            capabilities.push(Capability {
                kind: CapabilityKind::Connector,
                id: config.id.unwrap_or_else(|| id.clone()),
                path: PackagePath::new("plugin.json")?,
                runtime: None,
            });
        }
        previews.insert(
            id,
            crate::model::McpPreview {
                api_url: server.api_url,
                tools: server.tools.unwrap_or_default(),
                label: BTreeMap::from([("en".into(), label)]),
                ..Default::default()
            },
        );
    }
    Ok(json!({
        "publisher":owner.publisher, "source":owner.source, "packageType":"plugin",
        "icon":ash["icon"],
        "uiTargets":ash["supported_windows"], "overview":ash["metadata"]["ash/overview"].as_str().map(|text| json!({"en":text})),
        "capabilities":capabilities, "mcpPreviews":previews
    }))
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
    let archived = super::archived_manifest(bytes);
    let unified = |v: &Value| SERVICE_FIELDS.iter().any(|key| v.get(key).is_some());
    let compact = unified(&value)
        || value["servers"]
            .as_object()
            .is_some_and(|m| m.values().any(unified));
    if compact
        && value["servers"]
            .as_object()
            .is_some_and(|m| !m.values().all(unified))
    {
        return Err("cannot mix legacy and unified server declarations".into());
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
    if !archived {
        ash.as_object_mut().unwrap().remove("displayName");
        listing.as_object_mut().unwrap().remove("displayName");
    }
    if compact && listing.get("icon").is_some() {
        ash["icon"] = listing["icon"].clone();
    }
    let mut servers = BTreeMap::new();
    let mut connectors = BTreeMap::new();
    let mut contributions = Vec::new();
    let mut slots = Vec::new();
    let mut capabilities = plugin.capabilities;
    let native_github =
        plugin.id == "github" && publisher == "ash" && *source == PackageSource::Official;
    for (id, source) in sources {
        if compact {
            ash["servers"][&id] = source.settings(&plugin.name)?;
        }
        // Native tools belong to the host. This declaration carries no executable
        // or credential authority, including when the archive is installed locally.
        if matches!(source.auth, Some(Auth::GitHub)) {
            if !compact
                || !native_github
                || id != "github-api"
                || source.api_url.as_deref() != Some("https://api.github.com")
                || source.mcp_url.is_some()
                || source.mcp_command.is_some()
                || source.mcp_args.is_some()
                || source.mcp_runtimes.is_some()
                || source.connector.is_some()
                || source.tools.is_some()
            {
                return Err("invalid GitHub product account binding".into());
            }
            continue;
        }
        let server = match (source.mcp_url, source.mcp_command, source.mcp_args) {
            (None, Some(command), args) if source.auth.is_none() => Server::Stdio {
                command,
                args: args.unwrap_or_default(),
                env: BTreeMap::new(),
                cwd: None,
                extensions: BTreeMap::new(),
            },
            (Some(url), None, None) if source.mcp_runtimes.is_none() => {
                crate::model::validate_credential_free_https_url(&url, "MCP endpoint")?;
                Server::Http {
                    url,
                    extensions: BTreeMap::new(),
                }
            }
            _ => {
                return Err(format!(
                    "server '{id}' needs an HTTPS MCP URL or a local command. Only HTTPS MCP supports OAuth"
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
                label: match &source.name {
                    Some(name) => BTreeMap::from([("en".into(), name.clone())]),
                    None => source.label,
                },
                description: source.description,
                ..Default::default()
            });
        }
        if source.auth.is_some() || source.connector.is_some() {
            let config = source.connector.unwrap_or_default();
            let key = config.id.as_deref().unwrap_or(&id);
            let name = config
                .name
                .as_ref()
                .or(source.name.as_ref())
                .unwrap_or(&plugin.name);
            if !crate::model::valid_developer_name(name) || key.contains('/') {
                return Err("invalid connector name or id".into());
            }
            if compact {
                if capabilities
                    .iter()
                    .any(|c| c.kind == CapabilityKind::Connector && c.id == key)
                {
                    return Err("duplicate connector binding".into());
                }
                capabilities.push(Capability {
                    kind: CapabilityKind::Connector,
                    id: key.to_owned(),
                    path: PackagePath::new("plugin.json")?,
                    runtime: None,
                });
                servers.insert(id, server);
                continue;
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
            schema: if archived {
                super::ARCHIVED_MCP
            } else {
                MCP_SCHEMA
            }
            .into(),
            servers,
        };
        let mut bytes = serde_json::to_vec_pretty(&config).map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        if bytes.len() > 65536 {
            return Err("generated mcp.json exceeds 64 KiB".into());
        }
        Some(bytes)
    };
    let mut extensions = json!({"io.github.chogng.ash":ash});
    let listing = if compact {
        Some(listing)
    } else {
        extensions[NAMESPACE] = listing;
        None
    };
    let manifest = PublishedManifest {
        schema: if archived {
            super::ARCHIVED_SCHEMA
        } else {
            SCHEMA
        },
        name: plugin.id,
        display_name: (!archived).then_some(plugin.name),
        version: plugin.version,
        description: summary,
        author: plugin.author.map(|name| json!({"name":name})),
        license: plugin.license,
        homepage: plugin.homepage,
        extensions,
    };
    let bytes = if compact {
        let mut bytes = serde_json::to_vec_pretty(&manifest).map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        bytes
    } else {
        // Preserve the original sorted JSON bytes for historical releases.
        serde_json::to_vec(&json!(manifest)).map_err(|e| e.to_string())?
    };
    if bytes.len() > 1024 * 1024 {
        return Err("compiled plugin.json exceeds 1 MiB".into());
    }
    Ok(Some(CompiledSource {
        plugin: bytes,
        listing,
        mcp,
        connectors,
    }))
}
