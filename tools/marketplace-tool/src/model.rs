use std::collections::BTreeMap;
use std::fmt;
use std::path::Component;
use std::path::Path;
use std::path::PathBuf;

use semver::Version;
use semver::VersionReq;
use serde::Deserialize;
use serde::Serialize;
use serde_json::Value;

const MAX_PACKAGE_ID_BYTES: usize = 128;
const MAX_LOCAL_ID_BYTES: usize = 64;
const MAX_PATH_BYTES: usize = 512;
const MAX_CONSUMER_ID_BYTES: usize = 64;
const SHA256_PREFIX: &str = "sha256:";
const SHA256_HEX_BYTES: usize = 64;

/// Stable publisher-qualified identity of one Marketplace package.
#[derive(Clone, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String")]
pub(crate) struct PackageId(String);

impl PackageId {
    pub(crate) fn new(value: impl Into<String>) -> Result<Self, String> {
        let value = value.into();
        let Some((publisher, name)) = value.split_once('/') else {
            return Err(package_id_error());
        };
        if value.len() > MAX_PACKAGE_ID_BYTES
            || value.matches('/').count() != 1
            || !valid_identifier_segment(publisher)
            || !valid_identifier_segment(name)
        {
            return Err(package_id_error());
        }
        Ok(Self(value))
    }

    pub(crate) fn publisher(&self) -> &str {
        self.0
            .split_once('/')
            .expect("validated package ID contains one separator")
            .0
    }

    pub(crate) fn name(&self) -> &str {
        self.0
            .split_once('/')
            .expect("validated package ID contains one separator")
            .1
    }
}

impl fmt::Display for PackageId {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0)
    }
}

impl TryFrom<String> for PackageId {
    type Error = String;

    fn try_from(value: String) -> Result<Self, String> {
        Self::new(value)
    }
}

/// Exact semantic version of one Marketplace package.
#[derive(Clone, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub(crate) struct PackageVersion(Version);

impl PackageVersion {
    pub(crate) fn new(value: impl AsRef<str>) -> Result<Self, String> {
        Version::parse(value.as_ref())
            .map(Self)
            .map_err(|_| "package version must be valid SemVer".to_owned())
    }
}

impl fmt::Display for PackageVersion {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(formatter)
    }
}

/// Lowercase self-describing digest of an exact normalized package payload.
#[derive(Clone, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String")]
pub(crate) struct PackageDigest(String);

impl PackageDigest {
    pub(crate) fn new(value: impl Into<String>) -> Result<Self, String> {
        let value = value.into();
        let Some(hex) = value.strip_prefix(SHA256_PREFIX) else {
            return Err(digest_error());
        };
        if hex.len() != SHA256_HEX_BYTES
            || !hex
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        {
            return Err(digest_error());
        }
        Ok(Self(value))
    }

    pub(crate) fn from_hex(hex: impl fmt::LowerHex) -> Self {
        Self(format!("{SHA256_PREFIX}{hex:x}"))
    }
}

impl fmt::Display for PackageDigest {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0)
    }
}

impl TryFrom<String> for PackageDigest {
    type Error = String;

    fn try_from(value: String) -> Result<Self, String> {
        Self::new(value)
    }
}

/// Exact package identity used by revocations and signed catalog records.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct ExactPackageRef {
    pub(crate) id: PackageId,
    pub(crate) version: PackageVersion,
    pub(crate) digest: PackageDigest,
}

/// File counts and byte totals for one normalized package payload.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct PackageFileStats {
    pub(crate) file_count: u64,
    pub(crate) total_bytes: u64,
}

/// Signed metadata for one platform choice of a separately downloaded dependency.
#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct DownloadArtifact {
    pub(crate) target: String,
    pub(crate) sha256: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) size_bytes: Option<u64>,
}

/// Result of validating and scanning one package payload.
#[derive(Clone, Debug)]
pub(crate) struct PackageSnapshot {
    pub(crate) mcp_previews: BTreeMap<String, McpPreview>,
    pub(crate) mcp_downloads: Vec<Vec<DownloadArtifact>>,
    pub(crate) digest: PackageDigest,
    pub(crate) stats: PackageFileStats,
    pub(crate) consumer_metadata: ConsumerMetadata,
}

/// A repository package together with the snapshot produced by validation.
#[derive(Clone, Debug)]
pub(crate) struct Submission {
    pub(crate) root: PathBuf,
    pub(crate) manifest: PackageManifest,
    pub(crate) snapshot: PackageSnapshot,
    pub(crate) revoked: bool,
    pub(crate) unlisted: bool,
    pub(crate) recommendation_rank: Option<u32>,
}

/// Portable package-relative path used by a capability or consumer adapter.
#[derive(Clone, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String")]
pub(crate) struct PackagePath(String);

impl PackagePath {
    pub(crate) fn new(value: impl Into<String>) -> Result<Self, String> {
        let value = value.into();
        if value.is_empty()
            || value.len() > MAX_PATH_BYTES
            || value.contains('\\')
            || Path::new(&value).is_absolute()
            || Path::new(&value).components().any(
                |component| !matches!(component, Component::Normal(segment) if !segment.is_empty()),
            )
        {
            return Err(format!(
                "package path '{value}' is not a canonical relative path"
            ));
        }
        Ok(Self(value))
    }

    pub(crate) fn as_str(&self) -> &str {
        &self.0
    }
}

impl fmt::Display for PackagePath {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0)
    }
}

impl TryFrom<String> for PackagePath {
    type Error = String;

    fn try_from(value: String) -> Result<Self, String> {
        Self::new(value)
    }
}

/// Product windows declared by an author, separate from runtime and operating system.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum UiTarget {
    Ide,
    Agents,
}

/// A short English summary or a set of translations including English.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged)]
pub(crate) enum Description {
    Plain(String),
    Localized(BTreeMap<String, String>),
}

impl Description {
    pub(crate) fn english(&self) -> &str {
        match self {
            Self::Plain(text) => text,
            Self::Localized(translations) => &translations["en"],
        }
    }
}

/// Verified requests included in signed metadata, separate from display copy.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
pub(crate) enum McpPermission {
    Process { executable: PackagePath },
    Directory { access: DirectoryAccess },
    Network { hosts: Vec<String> },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum DirectoryAccess {
    Read,
    Write,
}

impl McpPermission {
    pub(crate) fn validate(&self) -> Result<(), String> {
        if let Self::Network { hosts } = self {
            let valid = |host: &String| {
                !host.is_empty()
                    && host.len() <= 253
                    && host == &host.to_ascii_lowercase()
                    && (host.parse::<std::net::IpAddr>().is_ok()
                        || host.split('.').all(|label| {
                            !label.is_empty()
                                && label.len() <= 63
                                && !label.starts_with('-')
                                && !label.ends_with('-')
                                && label
                                    .bytes()
                                    .all(|c| c.is_ascii_alphanumeric() || c == b'-')
                        }))
            };
            if hosts.is_empty() || !hosts.iter().all(valid) {
                return Err("network permissions require exact lowercase hosts".into());
            }
        }
        Ok(())
    }
}

/// Optional display data, separate from the runnable MCP definition.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct McpPreview {
    #[serde(rename = "api_url", skip_serializing_if = "Option::is_none")]
    pub(crate) api_url: Option<String>,
    // Derived from the verified transport when building the signed target.
    #[serde(skip)]
    pub(crate) mcp_url: Option<String>,
    #[serde(skip)]
    pub(crate) hosting: String,
    // Derived from the package, never accepted as preview copy.
    #[serde(skip)]
    pub(crate) requests: Vec<McpPermission>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) label: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) description: BTreeMap<String, String>,
    pub(crate) tools: Vec<String>,
    // Only connector definitions can supply this relationship.
    #[serde(skip_deserializing, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) connectors: BTreeMap<String, String>,
}

impl McpPreview {
    pub(crate) fn validate(&self) -> Result<(), String> {
        if let Some(url) = &self.api_url {
            validate_display_url(url, "api_url")?;
        }
        for (field, text, limit) in [
            ("label", &self.label, 128),
            ("description", &self.description, 512),
        ] {
            if !text.is_empty()
                && (!text.contains_key("en")
                    || text.len() > 32
                    || text.iter().any(|(locale, value)| {
                        !valid_locale(locale)
                            || value.trim().is_empty()
                            || value.len() > limit
                            || value.chars().any(char::is_control)
                    }))
            {
                return Err(format!("invalid localized MCP preview {field}"));
            }
        }
        if self.tools.len() > 256
            || self.tools.iter().any(|name| {
                name.is_empty()
                    || name.len() > 128
                    || !name
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
            })
            || self
                .tools
                .iter()
                .collect::<std::collections::BTreeSet<_>>()
                .len()
                != self.tools.len()
        {
            return Err("MCP preview requires up to 256 unique tool names of 1–128 ASCII letters, digits, dots, underscores or hyphens".into());
        }
        Ok(())
    }
}

/// Product-independent catalog metadata signed by the Marketplace.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct PackageManifest {
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) mcp_previews: BTreeMap<String, McpPreview>,
    pub(crate) schema_version: u32,
    pub(crate) package_type: PackageType,
    pub(crate) source: PackageSource,
    pub(crate) id: PackageId,
    pub(crate) version: PackageVersion,
    pub(crate) display_name: String,
    pub(crate) description: Description,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) developer: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) updated_at: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) overview: Option<BTreeMap<String, String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) homepage: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) show_download_count: Option<bool>,
    /// Preserve the signed field on published versions. New packages carry LICENSE in the ZIP.
    #[serde(
        rename = "license",
        default,
        deserialize_with = "deserialize_legacy_license",
        skip_serializing_if = "Option::is_none"
    )]
    pub(crate) legacy_license: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) icon: Option<PackagePath>,
    /// Omission must preserve legacy serialized bytes and package identity.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) ui_targets: Option<Vec<UiTarget>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) upstream: Option<UpstreamReference>,
    pub(crate) capabilities: Vec<Capability>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) languages: Vec<LanguageDeclaration>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) localizations: Vec<LocalizationDeclaration>,
    /// Legacy schema 1 transition metadata retained for immutable package verification.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) consumers: BTreeMap<String, ConsumerDeclaration>,
}

// A missing field is valid, but an explicit null was never a valid license string.
fn deserialize_legacy_license<'de, D: serde::Deserializer<'de>>(
    deserializer: D,
) -> Result<Option<String>, D::Error> {
    String::deserialize(deserializer).map(Some)
}

pub(crate) fn valid_developer_name(name: &str) -> bool {
    !name.is_empty()
        && name.trim() == name
        && name.len() <= 128
        && !name.chars().any(char::is_control)
}

impl PackageManifest {
    pub(crate) fn identity(&self) -> (&PackageId, &PackageVersion) {
        (&self.id, &self.version)
    }

    /// Additional rules for templates and releases absent from the base revision.
    pub(crate) fn validate_new_release(&self) -> Result<(), String> {
        if self.schema_version != 2 {
            return Err("new releases require schemaVersion 2".into());
        }
        if self.legacy_license.is_some() {
            return Err(
                "omit license from new manifests and include LICENSE in the package root".into(),
            );
        }
        if self.package_type == PackageType::Mcp {
            return Err("publish MCP servers as a plugin under src/plugins with mcp.json".into());
        }
        if !matches!(self.package_type, PackageType::Plugin | PackageType::Skill) {
            return Err("publish assets as a plugin under src/plugins".into());
        }
        if self.package_type == PackageType::Plugin
            && self.source == PackageSource::Official
            && (self.developer.is_none() || self.updated_at.is_none())
        {
            return Err("new official plugins require developer and updatedAt".into());
        }
        Ok(())
    }

    fn validate_presentation(&self) -> Result<(), String> {
        if self.developer.is_some() || self.updated_at.is_some() {
            if let Some(developer) = &self.developer
                && !valid_developer_name(developer)
            {
                return Err("developer must be a plain name of 1–128 bytes".into());
            }
            if let Some(date) = &self.updated_at
                && (date.len() != 10
                    || date.parse::<jiff::civil::Date>().is_err()
                    || date.starts_with("0000"))
            {
                return Err("updatedAt must be a calendar date in YYYY-MM-DD format".into());
            }
        }
        if self.schema_version != 2
            && (self.homepage.is_some()
                || self.show_download_count.is_some()
                || self.overview.is_some()
                || matches!(self.description, Description::Localized(_)))
        {
            return Err(
                "localized copy, homepage and showDownloadCount require schemaVersion 2".into(),
            );
        }
        if let Some(homepage) = &self.homepage {
            validate_credential_free_https_url(homepage, "homepage")?;
        }
        let (descriptions, overviews) = match (&self.description, &self.overview) {
            (Description::Plain(text), None) => {
                if text.trim().is_empty() || text.len() > 4096 {
                    return Err("catalog manifest description is empty or too large".into());
                }
                return Ok(());
            }
            (Description::Localized(descriptions), Some(overview)) => (descriptions, overview),
            _ => return Err("localized description and overview must be supplied together".into()),
        };
        if descriptions.len() > 32
            || !descriptions.contains_key("en")
            || !descriptions.keys().eq(overviews.keys())
        {
            return Err(
                "description and overview must have matching languages including en, at most 32"
                    .into(),
            );
        }
        for (locale, description) in descriptions {
            if !valid_locale(locale) {
                return Err(format!("invalid language tag {locale}"));
            }
            if description.trim().is_empty()
                || description.contains(['\r', '\n'])
                || description.chars().count() > 120
            {
                return Err(format!(
                    "description ({locale}) must be a single line of 1–120 characters"
                ));
            }
            let overview = &overviews[locale];
            if overview.trim().is_empty()
                || overview.trim() == description.trim()
                || overview.len() > 4096
            {
                return Err(format!(
                    "overview ({locale}) must be distinct from description and contain 1–4096 bytes"
                ));
            }
        }
        Ok(())
    }

    pub(crate) fn validate(&self) -> Result<(), String> {
        if let Some(icon) = &self.icon
            && (self.schema_version != 2
                || !icon.as_str().ends_with(".svg")
                || icon.as_str().contains(':')
                || icon
                    .as_str()
                    .split('/')
                    .any(|part| matches!(part, "" | ".")))
        {
            return Err("icon must be a schema 2 package-relative .svg path".into());
        }
        if self.ui_targets.as_ref().is_some_and(|targets| {
            targets.is_empty()
                || targets.len() > 2
                || (targets.len() == 2 && targets[0] == targets[1])
        }) {
            return Err("uiTargets must contain ide, agents, or both without duplicates".into());
        }
        if !matches!(self.schema_version, 1 | 2) {
            return Err("catalog manifest schemaVersion must be 1 or 2".into());
        }
        if self.schema_version == 2 && !self.consumers.is_empty() {
            return Err(
                "catalog schemaVersion 2 must use product-local Marketplace integration instead of consumer metadata"
                    .into(),
            );
        }
        for (id, preview) in &self.mcp_previews {
            if !self
                .capabilities
                .iter()
                .any(|cap| cap.kind == CapabilityKind::Mcp && cap.id == *id)
            {
                return Err(format!("mcpPreviews refers to unknown MCP server '{id}'"));
            }
            preview.validate()?;
        }
        if let Some(upstream) = &self.upstream {
            if self.schema_version != 2
                || !self
                    .capabilities
                    .iter()
                    .any(|c| c.kind == CapabilityKind::Mcp)
            {
                return Err("upstream metadata requires a schema 2 MCP capability".into());
            }
            upstream.validate()?;
        }
        let provides = |kind| {
            self.package_type == kind
                || (self.package_type == PackageType::Plugin
                    && self
                        .capabilities
                        .iter()
                        .any(|c| c.asset_type() == Some(kind)))
        };
        if provides(PackageType::Language) {
            if self.languages.is_empty() {
                return Err("language packages must declare at least one language".into());
            }
        } else if !self.languages.is_empty() {
            return Err("languages require a language asset".into());
        }
        if provides(PackageType::Localization) {
            if self.localizations.len() != 1 {
                return Err("localization packages must declare exactly one localization".into());
            }
        } else if !self.localizations.is_empty() {
            return Err("localizations require a localization asset".into());
        }
        self.validate_presentation()?;
        if self.display_name.trim().is_empty() || self.display_name.len() > 4096 {
            return Err("catalog manifest displayName is empty or too large".into());
        }
        if let Some(license) = &self.legacy_license {
            if license.trim().is_empty() || license.len() > 4096 {
                return Err("catalog manifest license is empty or too large".into());
            }
        } else if self.schema_version == 1 {
            return Err("catalog schemaVersion 1 requires license".into());
        }
        if self.capabilities.is_empty() {
            return Err("catalog manifest must declare at least one capability".into());
        }
        let mut capability_ids = std::collections::BTreeSet::new();
        let mut capability_paths = std::collections::BTreeSet::new();
        for capability in &self.capabilities {
            let allowed = match self.package_type {
                PackageType::Plugin => {
                    (self.schema_version == 2 && capability.asset_type().is_some())
                        || matches!(
                            capability.kind,
                            CapabilityKind::Skill
                                | CapabilityKind::Mcp
                                | CapabilityKind::Cli
                                | CapabilityKind::Connector
                                | CapabilityKind::Executable
                        )
                }
                PackageType::Skill => capability.kind == CapabilityKind::Skill,
                PackageType::Mcp => capability.kind == CapabilityKind::Mcp,
                PackageType::Language | PackageType::Editor => matches!(
                    capability.kind,
                    CapabilityKind::Asset | CapabilityKind::Executable
                ),
                PackageType::Theme | PackageType::Localization => {
                    capability.kind == CapabilityKind::Asset
                }
            };
            if !allowed {
                return Err(format!(
                    "capability kind '{}' is not valid for {} packages",
                    capability.kind, self.package_type
                ));
            }
            if !valid_local_id(&capability.id) {
                return Err(format!("capability ID '{}' is invalid", capability.id));
            }
            if capability.kind == CapabilityKind::Cli
                && (self.schema_version != 2 || !capability.path.as_str().starts_with("cli/"))
            {
                return Err("CLI requires a schemaVersion 2 plugin entrypoint under cli/".into());
            }
            let executable = matches!(
                capability.kind,
                CapabilityKind::Executable | CapabilityKind::Cli
            );
            if capability.runtime.is_some() && !executable {
                return Err(format!(
                    "non-executable capability '{}' must not declare runtime",
                    capability.id
                ));
            }
            if self.schema_version == 1 && capability.runtime.is_some() {
                return Err(format!(
                    "catalog schemaVersion 1 capability '{}' must not declare runtime",
                    capability.id
                ));
            }
            if self.schema_version == 2 && executable && capability.runtime.is_none() {
                return Err(format!(
                    "catalog schemaVersion 2 executable capability '{}' must declare runtime",
                    capability.id
                ));
            }
            // The signed v1 projection uses executable for both kinds.
            let wire_kind = if executable {
                CapabilityKind::Executable
            } else {
                capability.kind
            };
            if !capability_ids.insert((wire_kind, &capability.id)) {
                return Err(format!("capability '{}' is duplicated", capability.id));
            }
            if !capability_paths.insert(&capability.path)
                && !matches!(
                    (capability.kind, capability.path.as_str()),
                    (CapabilityKind::Mcp, "mcp.json") | (CapabilityKind::Connector, "plugin.json")
                )
            {
                return Err(format!("capability path '{}' is reused", capability.path));
            }
        }
        if self.package_type == PackageType::Plugin
            && !self.capabilities.iter().any(|capability| {
                matches!(
                    capability.kind,
                    CapabilityKind::Connector
                        | CapabilityKind::Mcp
                        | CapabilityKind::Cli
                        | CapabilityKind::Asset
                )
            })
        {
            return Err(
                "plugin packages must declare at least one connector, mcp or cli capability or a supported asset".into(),
            );
        }
        if self.package_type == PackageType::Editor
            && (self.schema_version != 2
                || self
                    .capabilities
                    .iter()
                    .filter(|capability| capability.kind == CapabilityKind::Asset)
                    .count()
                    != 1
                || !self.capabilities.iter().any(|capability| {
                    capability.kind == CapabilityKind::Asset && capability.path.as_str() == "editor"
                }))
        {
            return Err("editor packages must use schemaVersion 2 and expose exactly one editor/ asset capability".into());
        }
        if matches!(
            self.package_type,
            PackageType::Skill | PackageType::Mcp | PackageType::Localization
        ) && self.capabilities.len() != 1
        {
            return Err(format!(
                "{} packages must declare exactly one capability",
                self.package_type
            ));
        }
        let mut language_ids = std::collections::BTreeSet::new();
        for language in &self.languages {
            language.validate()?;
            if !language_ids.insert(&language.id) {
                return Err(format!("language '{}' is duplicated", language.id));
            }
            match self.schema_version {
                1 if language.language_server.is_some() => {
                    return Err(format!(
                        "catalog schemaVersion 1 language '{}' must use lsp instead of languageServer",
                        language.id
                    ));
                }
                2 if language.lsp => {
                    return Err(format!(
                        "catalog schemaVersion 2 language '{}' must use languageServer instead of lsp",
                        language.id
                    ));
                }
                2 => {
                    if let Some(server_id) = &language.language_server {
                        let capability = self.capabilities.iter().find(|capability| {
                            capability.kind == CapabilityKind::Executable
                                && capability.id == *server_id
                        });
                        let Some(capability) = capability else {
                            return Err(format!(
                                "language '{}' languageServer '{}' must reference an executable capability",
                                language.id, server_id
                            ));
                        };
                        if !capability.path.as_str().starts_with("server/") {
                            return Err(format!(
                                "language '{}' languageServer '{}' must reference an executable below server/",
                                language.id, server_id
                            ));
                        }
                    }
                }
                _ => {}
            }
        }
        for (consumer, declaration) in &self.consumers {
            if consumer.len() > MAX_CONSUMER_ID_BYTES || !valid_identifier_segment(consumer) {
                return Err(format!("consumer ID '{consumer}' is invalid"));
            }
            if let Some(requirement) = &declaration.compatibility {
                VersionReq::parse(requirement)
                    .map_err(|_| format!("consumer '{consumer}' compatibility is not SemVer"))?;
            }
            let expected = format!(".marketplace/consumers/{consumer}.json");
            if declaration.metadata_path.as_str() != expected {
                return Err(format!(
                    "consumer '{consumer}' metadataPath must be '{expected}'"
                ));
            }
        }
        for localization in &self.localizations {
            localization.validate()?;
        }
        Ok(())
    }
}

/// Signed pointer to the immutable upstream record used to import an MCP server.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct UpstreamReference {
    pub(crate) registry: UpstreamRegistry,
    pub(crate) name: String,
    pub(crate) version: PackageVersion,
    pub(crate) record_url: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) repository_url: Option<String>,
}

impl UpstreamReference {
    fn validate(&self) -> Result<(), String> {
        if self.name.trim().is_empty()
            || self.name.len() > 256
            || self.name.chars().any(char::is_control)
        {
            return Err("upstream name is empty or invalid".into());
        }
        validate_credential_free_https_url(&self.record_url, "upstream recordUrl")?;
        let record = url::Url::parse(&self.record_url)
            .map_err(|error| format!("upstream recordUrl is invalid: {error}"))?;
        if record.host_str() != Some("registry.modelcontextprotocol.io") {
            return Err(
                "official MCP upstream recordUrl must use registry.modelcontextprotocol.io".into(),
            );
        }
        if let Some(repository_url) = &self.repository_url {
            validate_credential_free_https_url(repository_url, "upstream repositoryUrl")?;
        }
        Ok(())
    }
}

/// Registry authority which supplied an imported upstream record.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum UpstreamRegistry {
    OfficialMcp,
}

pub(crate) fn validate_display_url(value: &str, label: &str) -> Result<(), String> {
    validate_credential_free_https_url(value, label)?;
    if !value.starts_with("https://")
        || value.contains(['?', '\\'])
        || value.chars().any(|c| c.is_whitespace() || c.is_control())
    {
        return Err(format!(
            "{label} must be a public HTTPS URL without query parameters"
        ));
    }
    Ok(())
}

pub(crate) fn validate_credential_free_https_url(value: &str, label: &str) -> Result<(), String> {
    let parsed = url::Url::parse(value).map_err(|error| format!("{label} is invalid: {error}"))?;
    if value.len() > 4096
        || parsed.scheme() != "https"
        || parsed.host_str().is_none()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
        || parsed.fragment().is_some()
    {
        return Err(format!(
            "{label} must be a credential-free HTTPS URL without a fragment"
        ));
    }
    Ok(())
}

/// Provenance label for a package submission.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum PackageSource {
    Official,
    ThirdParty,
}

impl fmt::Display for PackageSource {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Official => formatter.write_str("official"),
            Self::ThirdParty => formatter.write_str("thirdParty"),
        }
    }
}

/// Physical package family owned by the Marketplace source tree.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum PackageType {
    Plugin,
    Skill,
    Mcp,
    Language,
    Editor,
    Theme,
    Localization,
}

impl Capability {
    /// Asset roots are part of the signed contract. IDs are chosen by the publisher.
    pub(crate) fn asset_type(&self) -> Option<PackageType> {
        if self.kind != CapabilityKind::Asset {
            return None;
        }
        match self.path.as_str() {
            "language" => Some(PackageType::Language),
            "editor" => Some(PackageType::Editor),
            "theme" => Some(PackageType::Theme),
            "localization" => Some(PackageType::Localization),
            _ => None,
        }
    }
}

impl PackageType {
    pub(crate) fn all() -> [Self; 7] {
        [
            Self::Plugin,
            Self::Skill,
            Self::Mcp,
            Self::Language,
            Self::Editor,
            Self::Theme,
            Self::Localization,
        ]
    }

    pub(crate) fn family_directory(self) -> &'static str {
        match self {
            Self::Plugin => "plugins",
            Self::Skill => "skills",
            Self::Mcp => "mcp",
            Self::Language => "languages",
            Self::Editor => "editors",
            Self::Theme => "themes",
            Self::Localization => "localizations",
        }
    }

    pub(crate) fn from_family_directory(value: &str) -> Option<Self> {
        Self::all()
            .into_iter()
            .find(|package_type| package_type.family_directory() == value)
    }
}

impl fmt::Display for PackageType {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Plugin => formatter.write_str("plugin"),
            Self::Skill => formatter.write_str("skill"),
            Self::Mcp => formatter.write_str("mcp"),
            Self::Language => formatter.write_str("language"),
            Self::Editor => formatter.write_str("editor"),
            Self::Theme => formatter.write_str("theme"),
            Self::Localization => formatter.write_str("localization"),
        }
    }
}

/// One discoverable capability contained in a package payload.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Capability {
    pub(crate) kind: CapabilityKind,
    pub(crate) id: String,
    pub(crate) path: PackagePath,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) runtime: Option<ExecutableRuntime>,
}

/// Product-independent language discovery metadata for a package.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct LanguageDeclaration {
    pub(crate) id: String,
    pub(crate) display_name: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) aliases: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) file_extensions: Vec<String>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub(crate) lsp: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) language_server: Option<String>,
}

/// Product-independent metadata for one locale catalog package.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct LocalizationDeclaration {
    pub(crate) locale: String,
    pub(crate) language_name: String,
    pub(crate) localized_language_name: String,
}

impl LocalizationDeclaration {
    fn validate(&self) -> Result<(), String> {
        if !valid_locale(&self.locale) {
            return Err(format!("localization locale '{}' is invalid", self.locale));
        }
        for (label, value) in [
            ("languageName", self.language_name.as_str()),
            (
                "localizedLanguageName",
                self.localized_language_name.as_str(),
            ),
        ] {
            if value.trim().is_empty() || value.len() > 128 {
                return Err(format!(
                    "localization '{}' {} is empty or too large",
                    self.locale, label
                ));
            }
        }
        Ok(())
    }
}

impl LanguageDeclaration {
    pub(crate) fn has_lsp(&self) -> bool {
        self.lsp || self.language_server.is_some()
    }

    fn validate(&self) -> Result<(), String> {
        if !valid_local_id(&self.id) {
            return Err(format!("language ID '{}' is invalid", self.id));
        }
        if self.display_name.trim().is_empty() || self.display_name.len() > 128 {
            return Err(format!(
                "language '{}' displayName is empty or too large",
                self.id
            ));
        }
        validate_unique_bounded_strings(&self.id, "alias", &self.aliases, 32, 64)?;
        for extension in &self.file_extensions {
            if extension.len() < 2
                || extension.len() > 32
                || !extension.starts_with('.')
                || extension[1..].contains(['/', '\\'])
                || extension.chars().any(char::is_whitespace)
            {
                return Err(format!(
                    "language '{}' file extension '{}' is invalid",
                    self.id, extension
                ));
            }
        }
        if self.file_extensions.len() > 64 {
            return Err(format!(
                "language '{}' declares too many file extensions",
                self.id
            ));
        }
        if self
            .file_extensions
            .iter()
            .collect::<std::collections::BTreeSet<_>>()
            .len()
            != self.file_extensions.len()
        {
            return Err(format!(
                "language '{}' declares a duplicate file extension",
                self.id
            ));
        }
        if let Some(server_id) = &self.language_server
            && !valid_local_id(server_id)
        {
            return Err(format!(
                "language '{}' languageServer capability ID '{}' is invalid",
                self.id, server_id
            ));
        }
        Ok(())
    }
}

/// How a consumer launches an executable capability from an unpacked package.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum ExecutableRuntime {
    /// Execute the capability path directly.
    Direct,
    /// Invoke the capability path with a consumer-provided Node.js runtime.
    Node,
}

/// Portable capability classes understood by the registry rather than a specific consumer.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum CapabilityKind {
    Skill,
    Mcp,
    Cli,
    Connector,
    Executable,
    Asset,
}

impl fmt::Display for CapabilityKind {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Skill => formatter.write_str("skill"),
            Self::Mcp => formatter.write_str("mcp"),
            Self::Cli => formatter.write_str("cli"),
            Self::Connector => formatter.write_str("connector"),
            Self::Executable => formatter.write_str("executable"),
            Self::Asset => formatter.write_str("asset"),
        }
    }
}

/// Opaque consumer adapter metadata shipped in a Marketplace-owned package slot.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct ConsumerDeclaration {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) compatibility: Option<String>,
    pub(crate) metadata_path: PackagePath,
}

pub(crate) type ConsumerMetadata = BTreeMap<String, Value>;

fn package_id_error() -> String {
    "package ID must use '<publisher>/<name>' with lowercase letters, digits, and single hyphens"
        .into()
}

fn digest_error() -> String {
    "package digest must use sha256 followed by 64 lowercase hex digits".into()
}

fn valid_local_id(value: &str) -> bool {
    value.len() <= MAX_LOCAL_ID_BYTES && valid_identifier_segment(value)
}

fn valid_locale(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 32
        && !value.starts_with('-')
        && !value.ends_with('-')
        && !value.contains("--")
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
}

fn validate_unique_bounded_strings(
    language_id: &str,
    label: &str,
    values: &[String],
    maximum_count: usize,
    maximum_bytes: usize,
) -> Result<(), String> {
    if values.len() > maximum_count {
        return Err(format!(
            "language '{}' declares too many {}s",
            language_id, label
        ));
    }
    let mut unique = std::collections::BTreeSet::new();
    for value in values {
        if value.trim().is_empty() || value.len() > maximum_bytes || !unique.insert(value) {
            return Err(format!(
                "language '{}' has an empty, oversized, or duplicate {}",
                language_id, label
            ));
        }
    }
    Ok(())
}

pub(crate) fn is_false(value: &bool) -> bool {
    !value
}

pub(crate) fn valid_identifier_segment(value: &str) -> bool {
    !value.is_empty()
        && !value.starts_with('-')
        && !value.ends_with('-')
        && !value.contains("--")
        && value
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-')
}

#[cfg(test)]
#[path = "model_tests.rs"]
mod tests;
