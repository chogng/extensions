use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fs;
use std::fs::File;
use std::fs::Metadata;
use std::io::Cursor;
use std::io::Read;
use std::io::Write;
use std::path::Path;
use std::path::PathBuf;

use serde::Deserialize;
use serde::Serialize;
use sha2::Digest;
use sha2::Sha256;
use zip::CompressionMethod;
use zip::DateTime;
use zip::ZipArchive;
use zip::ZipWriter;
use zip::write::SimpleFileOptions;

use crate::model::CapabilityKind;
use crate::model::ConsumerMetadata;
use crate::model::DownloadArtifact;
use crate::model::PackageDigest;
use crate::model::PackageFileStats;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageSnapshot;
use crate::model::PackageType;
use crate::model::Submission;

pub(crate) const MCP_DEFINITION_PATH: &str = "mcp/package.json";
const MAX_PACKAGE_FILES: u64 = 10_000;
const MAX_PACKAGE_FILE_BYTES: u64 = 16 * 1024 * 1024;
const MAX_PACKAGE_TOTAL_BYTES: u64 = 256 * 1024 * 1024;
const MAX_CONSUMER_METADATA_BYTES: u64 = 1024 * 1024;
const PACKAGE_DIGEST_DOMAIN: &[u8] = b"marketplace-package-v1\0";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ScannedEntryKind {
    Directory,
    File,
}

struct ScannedPackage {
    connectors: BTreeMap<PackagePath, Vec<u8>>,
    digest: PackageDigest,
    entries: BTreeMap<PackagePath, ScannedEntryKind>,
    stats: PackageFileStats,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct FileSnapshot {
    size: u64,
    #[cfg(any(unix, windows))]
    volume: u64,
    #[cfg(any(unix, windows))]
    index: u64,
}

#[derive(Deserialize)]
struct LanguageAssetManifest {
    contributes: LanguageContributions,
}

#[derive(Deserialize)]
struct LanguageContributions {
    languages: Vec<LanguageAssetDeclaration>,
    #[serde(default)]
    grammars: Vec<LanguageGrammarDeclaration>,
    #[serde(default)]
    snippets: Vec<LanguageSnippetDeclaration>,
}

#[derive(Deserialize)]
struct LanguageAssetDeclaration {
    id: String,
    #[serde(default)]
    extensions: Vec<String>,
    #[serde(default)]
    configuration: Option<String>,
}

#[derive(Deserialize)]
struct LanguageGrammarDeclaration {
    #[serde(default)]
    language: Option<String>,
    path: String,
}

#[derive(Deserialize)]
struct LanguageSnippetDeclaration {
    language: String,
    path: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct LocalizationAssetManifest {
    schema_version: u32,
    locale: String,
    language_name: String,
    localized_language_name: String,
    catalog_version: String,
    bundles: BTreeMap<String, BTreeMap<String, String>>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct ThemePackageManifest {
    schema_version: u32,
    themes: Vec<ThemeDeclaration>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct ThemeDeclaration {
    id: String,
    display_name: String,
    appearance: ThemeAppearance,
    path: PackagePath,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
enum ThemeAppearance {
    Dark,
    Light,
}

#[derive(Deserialize, Serialize)]
#[serde(tag = "transport", rename_all = "camelCase", deny_unknown_fields)]
pub(crate) enum McpDefinition {
    Stdio {
        #[serde(rename = "schemaVersion")]
        schema_version: u32,
        command: PackagePath,
        #[serde(default)]
        args: Vec<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        runtime: Option<crate::mcp_runtime::RuntimeLock>,
    },
    Http {
        #[serde(rename = "schemaVersion")]
        schema_version: u32,
        url: String,
    },
}

pub(crate) fn load_package(
    root: &Path,
    manifest: &PackageManifest,
) -> Result<PackageSnapshot, String> {
    let root = validate_root(root)?;
    let scanned = scan_and_digest(&root, manifest.updated_at.as_deref())?;
    if manifest.schema_version == 2
        && scanned.entries.keys().any(|path| {
            path.as_str() == ".marketplace/consumers"
                || path.as_str().starts_with(".marketplace/consumers/")
        })
    {
        return Err(
            "schema 2 packages must not include legacy .marketplace/consumers metadata".into(),
        );
    }
    for name in ["README.md", "LICENSE"] {
        require_entry(
            &scanned.entries,
            &PackagePath::new(name)?,
            ScannedEntryKind::File,
            name,
        )?;
    }
    if let Some(icon) = &manifest.icon {
        require_entry(&scanned.entries, icon, ScannedEntryKind::File, "icon")?;
        let bytes = fs::read(root.join(icon.as_str()))
            .map_err(|error| format!("cannot read icon: {error}"))?;
        validate_icon(&bytes)?;
    }
    let mut mcp_previews = manifest.mcp_previews.clone();
    let mcp_downloads = validate_capabilities(&root, manifest, &scanned, &mut mcp_previews)?;
    validate_package_layout(&root, manifest, &scanned.entries)?;
    let consumer_metadata = read_consumer_metadata(&root, manifest, &scanned.entries)?;
    Ok(PackageSnapshot {
        mcp_previews,
        mcp_downloads,
        digest: scanned.digest,
        stats: scanned.stats,
        consumer_metadata,
    })
}

fn validate_icon(bytes: &[u8]) -> Result<(), String> {
    if !crate::icon::valid_icon(bytes) {
        return Err("icon must be a static SVG with a square viewBox, at most 64 KiB, using the supported geometry and colors".into());
    }
    Ok(())
}

pub(crate) fn archive_icon(archive: &[u8], icon: &PackagePath) -> Result<Vec<u8>, String> {
    let mut zip = ZipArchive::new(Cursor::new(archive)).map_err(|error| error.to_string())?;
    let mut bytes = Vec::new();
    zip.by_name(icon.as_str())
        .map_err(|error| format!("missing archive icon: {error}"))?
        .read_to_end(&mut bytes)
        .map_err(|error| format!("cannot read archive icon: {error}"))?;
    validate_icon(&bytes)?;
    Ok(bytes)
}

pub(crate) fn write_package(submission: &Submission, targets_root: &Path) -> Result<(), String> {
    let destination = targets_root.join(submission.manifest.package_target());
    let parent = destination
        .parent()
        .ok_or_else(|| "package target has no parent directory".to_owned())?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    write_deterministic_archive(
        &submission.root,
        &destination,
        submission.manifest.updated_at.as_deref(),
    )?;
    let archive = fs::read(&destination)
        .map_err(|error| format!("{} cannot be read: {error}", destination.display()))?;
    verify_archive_bytes(&archive, &submission.snapshot).map_err(|error| {
        format!(
            "{} does not match the validated package snapshot: {error}",
            destination.display()
        )
    })?;

    if let Some((icon, name)) = submission.manifest.icon_target() {
        let target = targets_root.join(name);
        fs::create_dir_all(target.parent().expect("icon target has a parent"))
            .map_err(|error| format!("cannot create icon directory: {error}"))?;
        fs::write(target, archive_icon(&archive, icon)?)
            .map_err(|error| format!("cannot write icon target: {error}"))?;
    }

    Ok(())
}

pub(crate) fn write_deterministic_archive(
    source: &Path,
    destination: &Path,
    updated_at: Option<&str>,
) -> Result<(), String> {
    // The ZIP uses filesystem component order. The digest uses portable path string order.
    let mut files = Vec::new();
    walk_directory(source, source, &mut BTreeMap::new(), &mut files, updated_at)?;
    files.sort_by(|a, b| a.1.cmp(&b.1));
    let output = fs::File::create(destination)
        .map_err(|error| format!("{} cannot be created: {error}", destination.display()))?;
    let mut archive = ZipWriter::new(output);

    for (relative, path, content) in files {
        let (bytes, permissions) = match content {
            FileContent::Generated(bytes) => (bytes, 0o644),
            FileContent::Original(expected) => {
                let metadata = fs::symlink_metadata(&path)
                    .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?;
                if independent_file(&path, &metadata)? != Some(expected) {
                    return Err(format!(
                        "{} changed during archive creation",
                        path.display()
                    ));
                }
                let bytes = fs::read(&path)
                    .map_err(|error| format!("{} cannot be read: {error}", path.display()))?;
                (bytes, archive_file_permissions(&metadata))
            }
        };
        let options = SimpleFileOptions::default()
            .compression_method(CompressionMethod::Deflated)
            .compression_level(Some(9))
            .last_modified_time(DateTime::default())
            .unix_permissions(permissions);
        archive
            .start_file(relative.as_str(), options)
            .map_err(|error| format!("{} cannot be archived: {error}", path.display()))?;
        archive
            .write_all(&bytes)
            .map_err(|error| format!("{} cannot be archived: {error}", path.display()))?;
    }
    archive
        .finish()
        .map_err(|error| format!("{} cannot be finalized: {error}", destination.display()))?;
    Ok(())
}

pub(crate) fn verify_archive_bytes(bytes: &[u8], expected: &PackageSnapshot) -> Result<(), String> {
    let mut archive = ZipArchive::new(Cursor::new(bytes))
        .map_err(|error| format!("package archive is invalid: {error}"))?;
    let mut entries = BTreeMap::<PackagePath, usize>::new();
    for index in 0..archive.len() {
        let entry = archive
            .by_index(index)
            .map_err(|error| format!("package archive entry {index} is invalid: {error}"))?;
        if entry.is_dir() {
            return Err(format!(
                "package archive contains directory entry '{}'",
                entry.name()
            ));
        }
        if entry
            .unix_mode()
            .is_some_and(|mode| mode & 0o170000 == 0o120000)
        {
            return Err(format!(
                "package archive entry '{}' is a symbolic link",
                entry.name()
            ));
        }
        let path = PackagePath::new(entry.name().to_owned()).map_err(|error| {
            format!(
                "package archive path '{}' is invalid: {error}",
                entry.name()
            )
        })?;
        if entries.insert(path.clone(), index).is_some() {
            return Err(format!("package archive path '{path}' is duplicated"));
        }
        if entries.len() as u64 > MAX_PACKAGE_FILES {
            return Err("package archive exceeds the 10000-file limit".into());
        }
    }

    let mut hasher = Sha256::new();
    hasher.update(PACKAGE_DIGEST_DOMAIN);
    let mut total_bytes = 0_u64;
    for (relative, index) in entries {
        let mut entry = archive
            .by_index(index)
            .map_err(|error| format!("package archive entry {index} is invalid: {error}"))?;
        let expected_bytes = entry.size();
        if expected_bytes > MAX_PACKAGE_FILE_BYTES {
            return Err(format!("package archive path '{relative}' exceeds 16 MiB"));
        }
        total_bytes = total_bytes
            .checked_add(expected_bytes)
            .ok_or_else(|| "package archive total size overflowed".to_owned())?;
        if total_bytes > MAX_PACKAGE_TOTAL_BYTES {
            return Err("package archive exceeds the 256 MiB total size limit".into());
        }
        update_length(&mut hasher, relative.as_str().len() as u64);
        hasher.update(relative.as_str().as_bytes());
        update_length(&mut hasher, expected_bytes);

        let mut bytes_read = 0_u64;
        let mut buffer = [0_u8; 8192];
        loop {
            let count = entry.read(&mut buffer).map_err(|error| {
                format!("package archive path '{relative}' cannot be read: {error}")
            })?;
            if count == 0 {
                break;
            }
            bytes_read = bytes_read
                .checked_add(count as u64)
                .ok_or_else(|| "package archive file size overflowed".to_owned())?;
            if bytes_read > expected_bytes {
                return Err(format!(
                    "package archive path '{relative}' contains more bytes than declared"
                ));
            }
            hasher.update(&buffer[..count]);
        }
        if bytes_read != expected_bytes {
            return Err(format!(
                "package archive path '{relative}' contains fewer bytes than declared"
            ));
        }
    }

    let actual_digest = PackageDigest::from_hex(hasher.finalize());
    if actual_digest != expected.digest {
        return Err(format!(
            "digest is {actual_digest}, expected {}",
            expected.digest
        ));
    }
    let actual_stats = PackageFileStats {
        file_count: archive.len() as u64,
        total_bytes,
    };
    if actual_stats != expected.stats {
        return Err(format!(
            "file stats are {} files/{} bytes, expected {} files/{} bytes",
            actual_stats.file_count,
            actual_stats.total_bytes,
            expected.stats.file_count,
            expected.stats.total_bytes
        ));
    }
    Ok(())
}

#[cfg(unix)]
fn archive_file_permissions(metadata: &Metadata) -> u32 {
    use std::os::unix::fs::PermissionsExt;

    if metadata.permissions().mode() & 0o111 != 0 {
        0o755
    } else {
        0o644
    }
}

#[cfg(not(unix))]
fn archive_file_permissions(_: &Metadata) -> u32 {
    0o644
}

fn validate_root(root: &Path) -> Result<PathBuf, String> {
    let metadata = fs::symlink_metadata(root)
        .map_err(|error| format!("{} cannot be inspected: {error}", root.display()))?;
    if metadata.file_type().is_symlink() || !metadata.is_dir() {
        return Err(format!("{} must be a real directory", root.display()));
    }
    root.canonicalize()
        .map_err(|error| format!("{} cannot be canonicalized: {error}", root.display()))
}

// Both the digest and the ZIP consume the same file projection. Standard
// submissions keep the exact bytes of their checked-in manifests.
enum FileContent {
    Original(FileSnapshot),
    Generated(Vec<u8>),
}

fn scan_and_digest(root: &Path, updated_at: Option<&str>) -> Result<ScannedPackage, String> {
    let mut entries = BTreeMap::new();
    let mut files = Vec::new();
    walk_directory(root, root, &mut entries, &mut files, updated_at)?;
    files.sort_by(|left, right| left.0.cmp(&right.0));

    let mut hasher = Sha256::new();
    hasher.update(PACKAGE_DIGEST_DOMAIN);
    let mut total_bytes = 0_u64;
    for (relative, absolute, content) in &files {
        let size = match content {
            FileContent::Original(snapshot) => snapshot.size,
            FileContent::Generated(bytes) => bytes.len() as u64,
        };
        total_bytes = total_bytes
            .checked_add(size)
            .ok_or_else(|| "package total size overflowed".to_owned())?;
        if total_bytes > MAX_PACKAGE_TOTAL_BYTES {
            return Err("package exceeds the 256 MiB total size limit".into());
        }
        update_length(&mut hasher, relative.as_str().len() as u64);
        hasher.update(relative.as_str().as_bytes());
        update_length(&mut hasher, size);
        match content {
            FileContent::Generated(bytes) => hasher.update(bytes),
            FileContent::Original(snapshot) => {
                hash_file(&mut hasher, absolute, relative, *snapshot)?
            }
        }
    }
    let file_count = files.len() as u64;
    let connectors = files
        .into_iter()
        .filter_map(|(path, _, content)| match content {
            FileContent::Generated(bytes)
                if path.as_str().starts_with("connectors/") || path.as_str() == "plugin.json" =>
            {
                Some((path, bytes))
            }
            _ => None,
        })
        .collect();
    Ok(ScannedPackage {
        connectors,
        digest: PackageDigest::from_hex(hasher.finalize()),
        entries,
        stats: PackageFileStats {
            file_count,
            total_bytes,
        },
    })
}

fn walk_directory(
    root: &Path,
    directory: &Path,
    entries: &mut BTreeMap<PackagePath, ScannedEntryKind>,
    files: &mut Vec<(PackagePath, PathBuf, FileContent)>,
    updated_at: Option<&str>,
) -> Result<(), String> {
    let mut children = fs::read_dir(directory)
        .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?;
    children.sort_by_key(std::fs::DirEntry::file_name);
    for child in children {
        let absolute = child.path();
        let relative_path = absolute
            .strip_prefix(root)
            .map_err(|_| "package entry escaped its root".to_owned())?;
        let relative = PackagePath::new(
            relative_path
                .to_str()
                .ok_or_else(|| "package path is not portable UTF-8".to_owned())?
                .replace('\\', "/"),
        )?;
        let metadata = fs::symlink_metadata(&absolute)
            .map_err(|error| format!("{} cannot be inspected: {error}", absolute.display()))?;
        if metadata.file_type().is_symlink() {
            return Err(format!("package path '{relative}' is a symbolic link"));
        }
        if metadata.is_dir() {
            entries.insert(relative, ScannedEntryKind::Directory);
            walk_directory(root, &absolute, entries, files, updated_at)?;
            continue;
        }
        let Some(snapshot) = independent_file(&absolute, &metadata)? else {
            return Err(format!(
                "package path '{relative}' is not an independent regular file"
            ));
        };
        if snapshot.size > MAX_PACKAGE_FILE_BYTES {
            return Err(format!("package path '{relative}' exceeds 16 MiB"));
        }
        if files.len() as u64 >= MAX_PACKAGE_FILES {
            return Err("package exceeds the 10000-file limit".into());
        }
        entries.insert(relative.clone(), ScannedEntryKind::File);
        if relative.as_str() == "plugin.json" {
            let bytes = crate::validate::read_regular(&absolute, 1024 * 1024)?;
            let observed = fs::symlink_metadata(&absolute).map_err(|e| e.to_string())?;
            if bytes.len() as u64 != snapshot.size
                || independent_file(&absolute, &observed)? != Some(snapshot)
            {
                return Err("plugin.json changed during validation".into());
            }
            if let Some(compiled) = crate::agent::compile_source(&bytes, updated_at)? {
                files.push((relative, absolute, FileContent::Generated(compiled.plugin)));
                if (compiled.listing.is_some() || !compiled.connectors.is_empty())
                    && root
                        .join("connectors")
                        .try_exists()
                        .map_err(|e| e.to_string())?
                {
                    return Err("inline connectors and connectors/ cannot be combined".into());
                }
                for (name, bytes) in compiled.connectors {
                    if files.len() as u64 >= MAX_PACKAGE_FILES {
                        return Err("package exceeds the 10000-file limit".into());
                    }
                    entries.insert(name.clone(), ScannedEntryKind::File);
                    let path = root.join(name.as_str());
                    files.push((name, path, FileContent::Generated(bytes)));
                }
                if let Some(mcp) = compiled.mcp {
                    let path = root.join("mcp.json");
                    if path.try_exists().map_err(|e| e.to_string())? {
                        return Err("inline MCP and mcp.json cannot be combined".into());
                    }
                    if files.len() as u64 >= MAX_PACKAGE_FILES {
                        return Err("package exceeds the 10000-file limit".into());
                    }
                    let name = PackagePath::new("mcp.json")?;
                    entries.insert(name.clone(), ScannedEntryKind::File);
                    files.push((name, path, FileContent::Generated(mcp)));
                }
                continue;
            }
        }
        files.push((relative, absolute, FileContent::Original(snapshot)));
    }
    Ok(())
}

fn validate_capabilities(
    root: &Path,
    manifest: &PackageManifest,
    scanned: &ScannedPackage,
    previews: &mut BTreeMap<String, crate::model::McpPreview>,
) -> Result<Vec<Vec<DownloadArtifact>>, String> {
    let entries = &scanned.entries;
    let mut downloads = Vec::new();
    for capability in &manifest.capabilities {
        match capability.kind {
            CapabilityKind::Skill => {
                require_entry(
                    entries,
                    &capability.path,
                    ScannedEntryKind::Directory,
                    "Skill",
                )?;
                let skill_manifest = PackagePath::new(format!("{}/SKILL.md", capability.path))?;
                require_entry(entries, &skill_manifest, ScannedEntryKind::File, "SKILL.md")?;
            }
            CapabilityKind::Mcp => {
                require_entry(
                    entries,
                    &capability.path,
                    ScannedEntryKind::File,
                    "MCP definition",
                )?;
                downloads.extend(validate_mcp_manifest(
                    root,
                    &capability.path,
                    &capability.id,
                    entries,
                    previews.entry(capability.id.clone()).or_default(),
                )?);
            }
            CapabilityKind::Executable | CapabilityKind::Cli => {
                require_entry(
                    entries,
                    &capability.path,
                    ScannedEntryKind::File,
                    "executable",
                )?;
                if capability.kind != CapabilityKind::Cli
                    || capability.runtime == Some(crate::model::ExecutableRuntime::Direct)
                {
                    validate_executable_mode(
                        &root.join(capability.path.as_str()),
                        &capability.path,
                    )?;
                }
            }
            CapabilityKind::Connector => {
                require_entry(
                    entries,
                    &capability.path,
                    ScannedEntryKind::File,
                    "connector definition",
                )?;
                let connector = match scanned.connectors.get(&capability.path) {
                    Some(bytes) => serde_json::from_slice(bytes).map_err(|e| e.to_string())?,
                    None => read_json_object::<serde_json::Value>(
                        &root.join(capability.path.as_str()),
                        "connector definition",
                    )?,
                };
                if capability.path.as_str() == "plugin.json" {
                    let servers = connector["extensions"]["io.github.chogng.ash"]["servers"]
                        .as_object()
                        .ok_or("missing servers")?;
                    let (server, settings) = servers
                        .iter()
                        .find(|(id, settings)| {
                            (settings["auth"] == "oauth" || settings.get("connector").is_some())
                                && settings["connector"]["id"].as_str().unwrap_or(id)
                                    == capability.id
                        })
                        .ok_or("missing connector binding")?;
                    let name = settings["connector"]
                        .get("name")
                        .unwrap_or(&settings["name"])
                        .as_str()
                        .ok_or("missing connector name")?;
                    previews
                        .entry(server.clone())
                        .or_default()
                        .connectors
                        .insert(capability.id.clone(), name.to_owned());
                    continue;
                }
                if let (Some(server), Some(name)) = (
                    connector["mcpServer"].as_str(),
                    connector["displayName"].as_str(),
                ) && connector["id"] == capability.id
                    && crate::model::valid_developer_name(name)
                    && manifest
                        .capabilities
                        .iter()
                        .any(|c| c.kind == CapabilityKind::Mcp && c.id == server)
                {
                    previews
                        .entry(server.to_owned())
                        .or_default()
                        .connectors
                        .insert(capability.id.clone(), name.to_owned());
                }
            }
            CapabilityKind::Asset => {
                if !entries.contains_key(&capability.path) {
                    return Err(format!(
                        "capability path '{}' does not exist",
                        capability.path
                    ));
                }
            }
        }
    }
    Ok(downloads)
}

#[cfg(unix)]
fn validate_executable_mode(path: &Path, relative: &PackagePath) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;

    let metadata = fs::metadata(path)
        .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?;
    if metadata.permissions().mode() & 0o111 == 0 {
        return Err(format!(
            "executable capability path '{relative}' must have an executable mode"
        ));
    }
    Ok(())
}

#[cfg(not(unix))]
fn validate_executable_mode(_: &Path, _: &PackagePath) -> Result<(), String> {
    Ok(())
}

fn validate_package_layout(
    root: &Path,
    manifest: &PackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
) -> Result<(), String> {
    match manifest.package_type {
        PackageType::Plugin => {
            for family in manifest.capabilities.iter().filter_map(|c| c.asset_type()) {
                validate_asset_layout(root, manifest, entries, family)?;
            }
            Ok(())
        }
        PackageType::Skill | PackageType::Mcp => {
            if entries.contains_key(&PackagePath::new("plugin.json")?) {
                // The Agent Plugins reader derived these capabilities from fixed paths.
                return Ok(());
            }
            let expected = if manifest.package_type == PackageType::Skill {
                "skill"
            } else {
                MCP_DEFINITION_PATH
            };
            if manifest.capabilities[0].path.as_str() != expected {
                return Err(format!(
                    "{} packages must expose {expected}",
                    manifest.package_type
                ));
            }
            Ok(())
        }
        family => validate_asset_layout(root, manifest, entries, family),
    }
}

fn validate_asset_layout(
    root: &Path,
    manifest: &PackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
    family: PackageType,
) -> Result<(), String> {
    match family {
        PackageType::Plugin | PackageType::Skill | PackageType::Mcp => unreachable!(),
        PackageType::Language => {
            if manifest.schema_version == 2 {
                let asset = read_asset_manifest(root, manifest, entries, family)?;
                validate_language_asset_manifest(asset, manifest, entries)?;
            } else {
                read_asset_manifest::<serde_json::Value>(root, manifest, entries, family)?;
            }
            validate_language_server(manifest)
        }
        // The public editor format stays opaque to the registry.
        PackageType::Editor => {
            read_asset_manifest::<serde_json::Value>(root, manifest, entries, family).map(|_| ())
        }
        PackageType::Theme => {
            let theme = read_asset_manifest(root, manifest, entries, family)?;
            validate_theme_manifest(root, theme, entries)
        }
        PackageType::Localization => {
            let catalog = read_asset_manifest(root, manifest, entries, family)?;
            validate_localization_layout(catalog, manifest)
        }
    }
}

fn validate_language_server(manifest: &PackageManifest) -> Result<(), String> {
    if manifest.languages.iter().any(|language| language.has_lsp())
        && !manifest.capabilities.iter().any(|capability| {
            capability.kind == CapabilityKind::Executable
                && capability.path.as_str().starts_with("server/")
        })
    {
        return Err(
            "language packages with lsp languages must expose an executable below server/".into(),
        );
    }
    Ok(())
}

fn validate_language_asset_manifest(
    asset_manifest: LanguageAssetManifest,
    manifest: &PackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
) -> Result<(), String> {
    let LanguageContributions {
        languages,
        grammars,
        snippets,
    } = asset_manifest.contributes;
    let mut asset_languages = BTreeMap::<String, BTreeSet<String>>::new();
    for language in languages {
        if let Some(configuration) = &language.configuration {
            require_language_asset_file(entries, configuration, "language configuration")?;
        }
        let extensions = language.extensions.into_iter().collect::<BTreeSet<_>>();
        if asset_languages
            .insert(language.id.clone(), extensions)
            .is_some()
        {
            return Err(format!(
                "language package.json declares language '{}' more than once",
                language.id
            ));
        }
    }
    for grammar in grammars {
        if let Some(language) = &grammar.language
            && !asset_languages.contains_key(language)
        {
            return Err(format!(
                "language grammar references undeclared language '{language}'"
            ));
        }
        require_language_asset_file(entries, &grammar.path, "language grammar")?;
    }
    for snippet in snippets {
        if !asset_languages.contains_key(&snippet.language) {
            return Err(format!(
                "language snippet references undeclared language '{}'",
                snippet.language
            ));
        }
        require_language_asset_file(entries, &snippet.path, "language snippet")?;
    }
    let catalog_languages = manifest
        .languages
        .iter()
        .map(|language| {
            (
                language.id.clone(),
                language
                    .file_extensions
                    .iter()
                    .cloned()
                    .collect::<BTreeSet<_>>(),
            )
        })
        .collect::<BTreeMap<_, _>>();
    if asset_languages != catalog_languages {
        return Err(format!(
            "language package.json language IDs and extensions must match catalog languages: expected {catalog_languages:?}, got {asset_languages:?}"
        ));
    }
    Ok(())
}

fn require_language_asset_file(
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
    reference: &str,
    label: &str,
) -> Result<(), String> {
    let relative = reference.strip_prefix("./").unwrap_or(reference);
    let path = PackagePath::new(format!("language/{relative}"))
        .map_err(|error| format!("{label} path '{reference}' is invalid: {error}"))?;
    require_entry(entries, &path, ScannedEntryKind::File, label)
}

fn validate_mcp_manifest(
    root: &Path,
    manifest_path: &PackagePath,
    id: &str,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
    preview: &mut crate::model::McpPreview,
) -> Result<Vec<Vec<DownloadArtifact>>, String> {
    let mut downloads = Vec::new();
    let path = root.join(manifest_path.as_str());
    let manifest: McpDefinition = if manifest_path.as_str() == "mcp.json" {
        crate::agent::definition(root, id)?
    } else {
        read_json_object(&path, "archived MCP definition")?
    };
    match manifest {
        McpDefinition::Stdio {
            schema_version,
            command,
            args,
            runtime,
        } => {
            if schema_version != 1 {
                return Err("MCP definition schemaVersion must be 1".into());
            }
            preview.hosting = "local".into();
            preview.requests.insert(
                0,
                crate::model::McpPermission::Process {
                    executable: command.clone(),
                },
            );
            if args.len() > 64 || args.iter().any(|argument| argument.len() > 4096) {
                return Err("MCP stdio args are too large".into());
            }
            require_entry(entries, &command, ScannedEntryKind::File, "MCP command")?;
            if let Some(runtime) = runtime {
                // The Agent Plugins reader enforces the same bound on generated and on-disk mcp.json.
                if manifest_path.as_str() != "mcp.json"
                    && fs::metadata(&path)
                        .map_err(|error| error.to_string())?
                        .len()
                        > 64 * 1024
                {
                    return Err("MCP runtime definition exceeds 64 KiB".into());
                }
                runtime.validate(command.as_str()).map_err(str::to_owned)?;
                downloads.extend(runtime.downloads());
                for (relative, digest) in runtime.bundled_archives() {
                    let relative = PackagePath::new(relative)?;
                    require_entry(
                        entries,
                        &relative,
                        ScannedEntryKind::File,
                        "bundled MCP dependency",
                    )?;
                    let path = root.join(relative.as_str());
                    let metadata =
                        fs::symlink_metadata(&path).map_err(|error| error.to_string())?;
                    let snapshot = independent_file(&path, &metadata)?
                        .ok_or_else(|| format!("invalid bundled MCP dependency '{relative}'"))?;
                    let mut hasher = Sha256::new();
                    hash_file(&mut hasher, &path, &relative, snapshot)?;
                    if format!("{:x}", hasher.finalize()) != digest {
                        return Err(format!(
                            "bundled MCP dependency '{relative}' has a SHA-256 mismatch"
                        ));
                    }
                }
            }
            validate_executable_mode(&root.join(command.as_str()), &command)?;
        }
        McpDefinition::Http {
            schema_version,
            url,
        } => {
            if schema_version != 1 {
                return Err("MCP definition schemaVersion must be 1".into());
            }
            if url.len() > 4096 || !(url.starts_with("https://") || url.starts_with("http://")) {
                return Err("MCP HTTP url must be an http or https URL".into());
            }
            preview.hosting = format!("{id}_hosted");
            // Review the host even when the URL contains a non-displayable query.
            if let Ok(endpoint) = url::Url::parse(&url)
                && endpoint.scheme() == "https"
                && let Some(host) = endpoint.host_str()
            {
                let request = crate::model::McpPermission::Network {
                    hosts: vec![host.to_owned()],
                };
                request.validate()?;
                preview.requests.push(request);
            }
            if crate::model::validate_display_url(&url, "MCP endpoint").is_ok() {
                preview.mcp_url = Some(url);
            }
        }
    }
    Ok(downloads)
}

fn validate_localization_layout(
    catalog: LocalizationAssetManifest,
    manifest: &PackageManifest,
) -> Result<(), String> {
    if catalog.schema_version != 1 {
        return Err("localization catalog schemaVersion must be 1".into());
    }
    let declaration = manifest
        .localizations
        .first()
        .ok_or_else(|| "localization package must declare a locale".to_owned())?;
    if catalog.locale != declaration.locale
        || catalog.language_name != declaration.language_name
        || catalog.localized_language_name != declaration.localized_language_name
    {
        return Err(format!(
            "localization catalog metadata does not match catalog declaration for '{}'",
            declaration.locale
        ));
    }
    if catalog.language_name.trim().is_empty()
        || catalog.localized_language_name.trim().is_empty()
        || catalog.language_name.len() > 128
        || catalog.localized_language_name.len() > 128
    {
        return Err("localization catalog language names are empty or too large".into());
    }
    if catalog.catalog_version.trim().is_empty() || catalog.catalog_version.len() > 128 {
        return Err("localization catalog catalogVersion is empty or too large".into());
    }
    if catalog.bundles.is_empty() {
        return Err("localization catalog must declare at least one bundle".into());
    }
    for (bundle, messages) in catalog.bundles {
        if bundle.trim().is_empty() || bundle.len() > 256 || messages.is_empty() {
            return Err(format!(
                "localization bundle '{}' is empty, too large, or has no messages",
                bundle
            ));
        }
        for (key, value) in messages {
            if key.trim().is_empty() || key.len() > 512 || value.len() > 64 * 1024 {
                return Err(format!(
                    "localization message '{}' in bundle '{}' is invalid",
                    key, bundle
                ));
            }
        }
    }
    Ok(())
}

fn validate_theme_manifest(
    root: &Path,
    theme_manifest: ThemePackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
) -> Result<(), String> {
    if theme_manifest.schema_version != 1 {
        return Err("theme package.json schemaVersion must be 1".into());
    }
    if theme_manifest.themes.is_empty() {
        return Err("theme package.json must declare at least one theme".into());
    }
    let mut ids = BTreeSet::new();
    let mut paths = BTreeSet::new();
    for theme in theme_manifest.themes {
        if theme.id.trim().is_empty() || theme.display_name.trim().is_empty() {
            return Err("theme id and displayName must not be empty".into());
        }
        if !ids.insert(theme.id.clone()) {
            return Err(format!("theme '{}' is duplicated", theme.id));
        }
        if !paths.insert(theme.path.clone()) {
            return Err(format!("theme path '{}' is reused", theme.path));
        }
        if !theme.path.as_str().starts_with("themes/") {
            return Err(format!(
                "theme '{}' path must be below theme/themes/",
                theme.id
            ));
        }
        let payload_path = PackagePath::new(format!("theme/{}", theme.path))?;
        require_entry(entries, &payload_path, ScannedEntryKind::File, "theme file")?;
        read_json_object::<serde_json::Value>(&root.join(payload_path.as_str()), "theme file")?;
        match theme.appearance {
            ThemeAppearance::Dark | ThemeAppearance::Light => {}
        }
    }
    Ok(())
}

fn read_asset_manifest<T: serde::de::DeserializeOwned>(
    root: &Path,
    manifest: &PackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
    family: PackageType,
) -> Result<T, String> {
    let asset_root = PackagePath::new(family.to_string())?;
    require_entry(
        entries,
        &asset_root,
        ScannedEntryKind::Directory,
        &format!("{family} assets"),
    )?;
    if !manifest
        .capabilities
        .iter()
        .any(|capability| capability.kind == CapabilityKind::Asset && capability.path == asset_root)
    {
        return Err(format!(
            "{family} packages must expose the {asset_root}/ directory as an asset capability"
        ));
    }
    let asset = PackagePath::new(format!("{asset_root}/package.json"))?;
    let label = format!("{family} package.json");
    require_entry(entries, &asset, ScannedEntryKind::File, &label)?;
    read_json_object(&root.join(asset.as_str()), &label)
}

fn read_consumer_metadata(
    root: &Path,
    manifest: &PackageManifest,
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
) -> Result<ConsumerMetadata, String> {
    let mut metadata = BTreeMap::new();
    let mut paths = BTreeSet::new();
    for (consumer, declaration) in &manifest.consumers {
        require_entry(
            entries,
            &declaration.metadata_path,
            ScannedEntryKind::File,
            "consumer metadata",
        )?;
        if !paths.insert(&declaration.metadata_path) {
            return Err(format!(
                "consumer metadata path '{}' is reused",
                declaration.metadata_path
            ));
        }
        let path = root.join(declaration.metadata_path.as_str());
        let file_metadata = fs::metadata(&path)
            .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?;
        if file_metadata.len() > MAX_CONSUMER_METADATA_BYTES {
            return Err(format!("consumer '{consumer}' metadata exceeds 1 MiB"));
        }
        let value = read_json_object(&path, &format!("consumer '{consumer}' metadata"))?;
        metadata.insert(consumer.clone(), value);
    }
    Ok(metadata)
}

fn read_json_object<T: serde::de::DeserializeOwned>(path: &Path, label: &str) -> Result<T, String> {
    let bytes =
        fs::read(path).map_err(|error| format!("{} cannot be read: {error}", path.display()))?;
    // Serde can also decode a struct from a positional array. Asset roots must be objects.
    if !bytes.trim_ascii_start().starts_with(b"{") {
        return Err(format!("{label} must be a JSON object"));
    }
    serde_json::from_slice(&bytes).map_err(|error| format!("{label} is invalid JSON: {error}"))
}

fn require_entry(
    entries: &BTreeMap<PackagePath, ScannedEntryKind>,
    path: &PackagePath,
    expected: ScannedEntryKind,
    label: &str,
) -> Result<(), String> {
    if entries.get(path) != Some(&expected) {
        return Err(format!(
            "{label} path '{path}' does not exist with the required file type"
        ));
    }
    Ok(())
}

fn hash_file(
    hasher: &mut Sha256,
    absolute: &Path,
    relative: &PackagePath,
    expected: FileSnapshot,
) -> Result<(), String> {
    let mut file = File::open(absolute)
        .map_err(|error| format!("package path '{relative}' cannot be read: {error}"))?;
    #[cfg(windows)]
    if windows_file_snapshot(&file)
        .map_err(|error| format!("package path '{relative}' cannot be inspected: {error}"))?
        != Some(expected)
    {
        return Err(format!(
            "package path '{relative}' changed during validation"
        ));
    }
    let mut bytes_read = 0_u64;
    let mut buffer = [0_u8; 64 * 1024];
    loop {
        let count = file
            .read(&mut buffer)
            .map_err(|error| format!("package path '{relative}' cannot be read: {error}"))?;
        if count == 0 {
            break;
        }
        bytes_read += count as u64;
        if bytes_read > MAX_PACKAGE_FILE_BYTES {
            return Err(format!(
                "package path '{relative}' changed during validation"
            ));
        }
        hasher.update(&buffer[..count]);
    }
    let observed = fs::symlink_metadata(absolute)
        .map_err(|error| format!("package path '{relative}' changed: {error}"))?;
    if bytes_read != expected.size || independent_file(absolute, &observed)? != Some(expected) {
        return Err(format!(
            "package path '{relative}' changed during validation"
        ));
    }
    Ok(())
}

fn update_length(hasher: &mut Sha256, length: u64) {
    hasher.update(length.to_be_bytes());
}

fn independent_file(_path: &Path, metadata: &Metadata) -> Result<Option<FileSnapshot>, String> {
    if metadata.file_type().is_symlink() || !metadata.is_file() {
        return Ok(None);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        Ok((metadata.nlink() == 1).then_some(FileSnapshot {
            size: metadata.len(),
            volume: metadata.dev(),
            index: metadata.ino(),
        }))
    }
    #[cfg(windows)]
    {
        File::open(_path)
            .and_then(|file| windows_file_snapshot(&file))
            .map_err(|error| format!("{} cannot be inspected: {error}", _path.display()))
    }
    #[cfg(not(any(unix, windows)))]
    {
        Ok(Some(FileSnapshot {
            size: metadata.len(),
        }))
    }
}

#[cfg(windows)]
fn windows_file_snapshot(file: &File) -> std::io::Result<Option<FileSnapshot>> {
    // Read all fields from one handle without requiring Rust's unstable windows_by_handle.
    let info = winapi_util::file::information(file)?;
    if info.file_index() == 0 {
        return Err(std::io::Error::other(
            "filesystem did not provide a file ID",
        ));
    }
    Ok((info.number_of_links() == 1).then_some(FileSnapshot {
        size: info.file_size(),
        volume: info.volume_serial_number(),
        index: info.file_index(),
    }))
}

#[cfg(test)]
#[path = "package_tests.rs"]
mod tests;
