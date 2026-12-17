use std::fs;
use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;
use std::path::PathBuf;
use std::process::Command;

use serde::Deserialize;
use serde::Serialize;
use serde_json::Value;
use serde_json::json;
use url::Url;

use crate::agent::{MCP_SCHEMA, NAMESPACE, SCHEMA};
use crate::layout::ReleasePaths;
use crate::model::Capability;
use crate::model::CapabilityKind;
use crate::model::Description;
use crate::model::PackageId;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageSource;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::UpstreamReference;
use crate::model::UpstreamRegistry;

const REGISTRY_BASE: &str = "https://registry.modelcontextprotocol.io";

#[derive(Debug, Deserialize)]
struct RegistryResponse {
    server: RegistryServer,
    #[serde(rename = "_meta")]
    metadata: RegistryResponseMetadata,
}

#[derive(Debug, Deserialize)]
struct RegistryResponseMetadata {
    #[serde(rename = "io.modelcontextprotocol.registry/official")]
    official: RegistryOfficialMetadata,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RegistryOfficialMetadata {
    status: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RegistryServer {
    name: String,
    #[serde(default)]
    title: Option<String>,
    description: String,
    version: String,
    #[serde(default)]
    repository: Option<RegistryRepository>,
    #[serde(default)]
    remotes: Vec<RegistryRemote>,
    #[serde(default)]
    packages: Vec<RegistryPackage>,
}

#[derive(Debug, Deserialize)]
struct RegistryRepository {
    #[serde(default)]
    url: Option<String>,
}

#[derive(Debug, Deserialize)]
struct RegistryRemote {
    #[serde(rename = "type")]
    transport: String,
    url: String,
    #[serde(default)]
    headers: Vec<Value>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RegistryPackage {
    registry_type: String,
    identifier: String,
    #[serde(default)]
    version: Option<String>,
    #[serde(default)]
    registry_base_url: Option<String>,
    #[serde(default)]
    runtime_hint: Option<String>,
    transport: RegistryTransport,
    #[serde(default)]
    environment_variables: Vec<RegistryInput>,
    #[serde(default)]
    package_arguments: Vec<RegistryInput>,
}

#[derive(Debug, Deserialize)]
struct RegistryTransport {
    #[serde(rename = "type")]
    transport: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RegistryInput {
    #[serde(default)]
    is_required: bool,
}

#[derive(Debug)]
enum ImportTransport {
    Http { url: String },
    Npm { identifier: String, version: String },
}

pub(crate) fn import_official_registry_server(
    repository_root: &Path,
    publisher: &str,
    server_name: &str,
    requested_version: &str,
) -> Result<(), String> {
    let record_url = registry_record_url(server_name, requested_version)?;
    let response = fetch_registry_record(&record_url)?;
    let imported = prepare_import(
        repository_root,
        publisher,
        server_name,
        requested_version,
        &record_url,
        response,
    )?;
    imported.write()?;
    println!(
        "imported official MCP Registry record {}@{} as {}",
        imported.upstream_name, imported.version, imported.package_id
    );
    println!(
        "review the generated README, permissions, license, and runtime requirements before publishing"
    );
    Ok(())
}

fn fetch_registry_record(record_url: &str) -> Result<RegistryResponse, String> {
    let output = Command::new("curl")
        .args([
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            record_url,
        ])
        .output()
        .map_err(|error| format!("curl is required to read the official MCP Registry: {error}"))?;
    if !output.status.success() {
        return Err(format!(
            "official MCP Registry request failed with {}: {}",
            output.status,
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("official MCP Registry returned invalid JSON: {error}"))
}

fn registry_record_url(server_name: &str, version: &str) -> Result<String, String> {
    if server_name.trim().is_empty() || server_name.chars().any(char::is_control) {
        return Err("MCP Registry server name is invalid".into());
    }
    if version != "latest" {
        PackageVersion::new(version)?;
    }
    let mut url = Url::parse(REGISTRY_BASE).expect("constant registry URL is valid");
    url.path_segments_mut()
        .expect("registry URL is hierarchical")
        .extend(["v0.1", "servers", server_name, "versions", version]);
    Ok(url.into())
}

struct PreparedImport {
    catalog_path: PathBuf,
    package_root: PathBuf,
    files: Vec<(PathBuf, Vec<u8>, bool)>,
    package_id: PackageId,
    upstream_name: String,
    version: PackageVersion,
}

impl PreparedImport {
    fn write(&self) -> Result<(), String> {
        if self.catalog_path.exists() || self.package_root.exists() {
            return Err(format!(
                "{}@{} already exists; published identities are never overwritten",
                self.package_id, self.version
            ));
        }
        fs::create_dir_all(&self.package_root).map_err(|error| {
            format!("{} cannot be created: {error}", self.package_root.display())
        })?;
        for (relative, bytes, executable) in &self.files {
            let path = self.package_root.join(relative);
            if let Some(parent) = path.parent() {
                fs::create_dir_all(parent)
                    .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
            }
            write_new_file(&path, bytes)?;
            if *executable {
                set_executable(&path)?;
            }
        }
        Ok(())
    }
}

fn prepare_import(
    repository_root: &Path,
    publisher: &str,
    requested_name: &str,
    requested_version: &str,
    record_url: &str,
    response: RegistryResponse,
) -> Result<PreparedImport, String> {
    if response.server.name != requested_name {
        return Err(format!(
            "registry returned server '{}', expected '{requested_name}'",
            response.server.name
        ));
    }
    if response.metadata.official.status != "active" {
        return Err(format!(
            "registry record is '{}', not active",
            response.metadata.official.status
        ));
    }
    let version = PackageVersion::new(&response.server.version)?;
    if requested_version != "latest" && requested_version != response.server.version {
        return Err(format!(
            "registry returned version {}, expected {requested_version}",
            response.server.version
        ));
    }
    let package_name = package_name(&response.server.name)?;
    let package_id = PackageId::new(format!("{publisher}/{package_name}"))?;
    let transport = select_transport(&response.server)?;
    let repository_url = response
        .server
        .repository
        .and_then(|repository| repository.url)
        .filter(|url| !url.trim().is_empty());
    let manifest = PackageManifest {
        schema_version: 2,
        package_type: PackageType::Plugin,
        source: PackageSource::ThirdParty,
        id: package_id.clone(),
        version: version.clone(),
        display_name: response
            .server
            .title
            .unwrap_or_else(|| humanize(&package_name)),
        description: Description::Plain(response.server.description),
        developer: None,
        updated_at: None,
        mcp_previews: Default::default(),
        overview: None,
        homepage: None,
        show_download_count: None,
        legacy_license: None,
        icon: None,
        ui_targets: None,
        upstream: Some(UpstreamReference {
            registry: UpstreamRegistry::OfficialMcp,
            name: response.server.name.clone(),
            version: version.clone(),
            record_url: fixed_record_url(&response.server.name, &response.server.version)?,
            repository_url: repository_url.clone(),
        }),
        capabilities: vec![Capability {
            kind: CapabilityKind::Mcp,
            id: package_name.clone(),
            path: PackagePath::new("mcp.json")?,
            runtime: None,
        }],
        languages: Vec::new(),
        localizations: Vec::new(),
        consumers: Default::default(),
    };
    manifest.validate()?;
    crate::validate::check_other_families(repository_root, &manifest)?;

    let plugin = json!({
        "$schema": SCHEMA,
        "name": package_name,
        "version": version,
        "description": manifest.description,
        "extensions": {
            (NAMESPACE): {
                "publisher": publisher,
                "packageType": manifest.package_type,
                "source": manifest.source,
                "displayName": manifest.display_name,
                "upstream": manifest.upstream
            }
        }
    });
    let mut files = vec![
        (PathBuf::from("plugin.json"), json_bytes(&plugin)?, false),
        (
            PathBuf::from("LICENSE"),
            mit_license().as_bytes().to_vec(),
            false,
        ),
        (
            PathBuf::from("README.md"),
            readme(&manifest, &transport, repository_url.as_deref(), record_url).into_bytes(),
            false,
        ),
    ];
    let definition = match transport {
        ImportTransport::Http { url } => json!({"type":"streamable-http","url":url}),
        ImportTransport::Npm {
            identifier,
            version,
        } => {
            let command = PackagePath::new("server/launch-mcp")?;
            files.push((
                PathBuf::from(command.as_str()),
                npm_launcher(&identifier, &version).into_bytes(),
                true,
            ));
            files.push((
                PathBuf::from("THIRD_PARTY_NOTICES.md"),
                third_party_notice(&identifier, &version, repository_url.as_deref()).into_bytes(),
                false,
            ));
            json!({"type":"stdio","command":format!("./{command}")})
        }
    };
    files.push((
        PathBuf::from("mcp.json"),
        json_bytes(&json!({
            "$schema": MCP_SCHEMA,
            "mcpServers": { (package_name.clone()): definition }
        }))?,
        false,
    ));
    let paths = ReleasePaths::new(manifest.package_type, &package_name, &version);
    Ok(PreparedImport {
        catalog_path: repository_root.join(paths.catalog),
        package_root: repository_root.join(paths.source),
        files,
        package_id,
        upstream_name: response.server.name,
        version,
    })
}

fn select_transport(server: &RegistryServer) -> Result<ImportTransport, String> {
    if let Some(remote) = server.remotes.iter().find(|remote| {
        remote.transport == "streamable-http"
            && remote.headers.is_empty()
            && valid_remote_url(&remote.url)
    }) {
        return Ok(ImportTransport::Http {
            url: remote.url.clone(),
        });
    }
    if let Some(package) = server.packages.iter().find(|package| {
        package.registry_type == "npm"
            && package.transport.transport == "stdio"
            && package.version.as_deref().is_some_and(exact_version)
            && package
                .registry_base_url
                .as_deref()
                .is_none_or(|url| url == "https://registry.npmjs.org")
            && package
                .runtime_hint
                .as_deref()
                .is_none_or(|runtime| runtime == "npx")
            && !package
                .environment_variables
                .iter()
                .any(|input| input.is_required)
            && !package
                .package_arguments
                .iter()
                .any(|input| input.is_required)
    }) {
        return Ok(ImportTransport::Npm {
            identifier: package.identifier.clone(),
            version: package
                .version
                .clone()
                .expect("selection requires a version"),
        });
    }
    Err("registry record has no directly importable transport; supported entries are credential-free HTTPS Streamable HTTP or exact-version npm stdio without required configuration".into())
}

fn valid_remote_url(value: &str) -> bool {
    Url::parse(value).is_ok_and(|url| {
        url.scheme() == "https"
            && url.host_str().is_some()
            && url.username().is_empty()
            && url.password().is_none()
            && url.fragment().is_none()
            && !value.contains(['{', '}'])
    })
}

fn exact_version(value: &str) -> bool {
    value != "latest" && PackageVersion::new(value).is_ok()
}

fn fixed_record_url(server_name: &str, version: &str) -> Result<String, String> {
    registry_record_url(server_name, version)
}

fn package_name(server_name: &str) -> Result<String, String> {
    let candidate = server_name.rsplit('/').next().unwrap_or(server_name);
    let mut slug = String::new();
    let mut separator = false;
    for character in candidate.chars() {
        if character.is_ascii_alphanumeric() {
            if separator && !slug.is_empty() {
                slug.push('-');
            }
            slug.push(character.to_ascii_lowercase());
            separator = false;
        } else {
            separator = true;
        }
    }
    // The historical marketplace/playwright ID belongs to a Skill.
    slug = match slug.as_str() {
        "playwright-mcp" => "playwright-browser".into(),
        name => name.strip_suffix("-mcp").unwrap_or(name).to_owned(),
    };
    PackageId::new(format!("registry/{slug}"))?;
    Ok(slug)
}

fn humanize(value: &str) -> String {
    value
        .split('-')
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut characters = part.chars();
            match characters.next() {
                Some(first) => format!("{}{}", first.to_ascii_uppercase(), characters.as_str()),
                None => String::new(),
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

fn json_bytes(value: &impl Serialize) -> Result<Vec<u8>, String> {
    let mut bytes = serde_json::to_vec_pretty(value)
        .map_err(|error| format!("generated JSON cannot be serialized: {error}"))?;
    bytes.push(b'\n');
    Ok(bytes)
}

fn npm_launcher(identifier: &str, version: &str) -> String {
    let package = serde_json::to_string(&format!("{identifier}@{version}"))
        .expect("npm package argument is serializable");
    format!(
        "#!/usr/bin/env node\n\nconst {{ spawn }} = require(\"node:child_process\");\n\nconst npx = process.platform === \"win32\" ? \"npx.cmd\" : \"npx\";\nconst child = spawn(npx, [\"--yes\", {package}, ...process.argv.slice(2)], {{ stdio: \"inherit\" }});\n\nchild.once(\"error\", (error) => {{\n  console.error(`Unable to start the pinned MCP package: ${{error.message}}`);\n  process.exitCode = 1;\n}});\n\nchild.once(\"exit\", (code, signal) => {{\n  if (signal) {{\n    process.kill(process.pid, signal);\n    return;\n  }}\n  process.exitCode = code ?? 1;\n}});\n"
    )
}

fn readme(
    manifest: &PackageManifest,
    transport: &ImportTransport,
    repository_url: Option<&str>,
    requested_record_url: &str,
) -> String {
    let upstream = manifest.upstream.as_ref().expect("import has upstream");
    let runtime = match transport {
        ImportTransport::Http { url } => format!(
            "This package registers the credential-free Streamable HTTP endpoint `{url}`. No local runtime is installed."
        ),
        ImportTransport::Npm {
            identifier,
            version,
        } => format!(
            "This package contains a thin launcher for the exact npm release `{identifier}@{version}`. Node.js plus `npm`/`npx` are required, and first launch may access the npm registry; later launches may use npm's cache."
        ),
    };
    let repository = repository_url
        .map(|url| format!("- Repository: <{url}>\n"))
        .unwrap_or_default();
    format!(
        "# {}\n\n{}\n\n## Installation recipe\n\n{}\n\n## Provenance\n\n- Official MCP Registry name: `{}`\n- Imported upstream version: `{}`\n- Immutable registry record: <{}>\n- Requested registry record: <{}>\n{}\nBeing listed by the official MCP Registry verifies registry publication and namespace/package ownership rules; it is not an endorsement by the Marketplace. Review permissions and configuration before publishing or activating this package.\n\n## License\n\nThe generated Marketplace metadata and launcher are MIT licensed. Upstream software is fetched separately and remains under its upstream license.\n",
        manifest.display_name,
        manifest.description.english(),
        runtime,
        upstream.name,
        upstream.version,
        upstream.record_url,
        requested_record_url,
        repository,
    )
}

fn third_party_notice(identifier: &str, version: &str, repository_url: Option<&str>) -> String {
    let repository = repository_url
        .map(|url| format!("\nUpstream repository: <{url}>\n"))
        .unwrap_or_default();
    format!(
        "# Third-party notices\n\nThis package does not redistribute `{identifier}@{version}` or its dependencies. Its launcher asks `npx` to obtain that exact upstream release at runtime. The upstream package and dependencies remain subject to their own licenses and notices.{repository}"
    )
}

fn mit_license() -> &'static str {
    "MIT License\n\nCopyright (c) 2026 Marketplace Contributors\n\nPermission is hereby granted, free of charge, to any person obtaining a copy\nof this software and associated documentation files (the \"Software\"), to deal\nin the Software without restriction, including without limitation the rights\nto use, copy, modify, merge, publish, distribute, sublicense, and/or sell\ncopies of the Software, and to permit persons to whom the Software is\nfurnished to do so, subject to the following conditions:\n\nThe above copyright notice and this permission notice shall be included in all\ncopies or substantial portions of the Software.\n\nTHE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\nIMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\nFITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\nAUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\nLIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\nOUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\nSOFTWARE.\n"
}

fn write_new_file(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|error| format!("{} cannot be created: {error}", path.display()))?;
    file.write_all(bytes)
        .map_err(|error| format!("{} cannot be written: {error}", path.display()))
}

#[cfg(unix)]
fn set_executable(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;

    let mut permissions = fs::metadata(path)
        .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?
        .permissions();
    permissions.set_mode(0o755);
    fs::set_permissions(path, permissions)
        .map_err(|error| format!("{} cannot be made executable: {error}", path.display()))
}

#[cfg(not(unix))]
fn set_executable(_: &Path) -> Result<(), String> {
    Ok(())
}

#[cfg(test)]
#[path = "import_mcp_tests.rs"]
mod tests;
