use std::collections::BTreeSet;
use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::Command;

use crate::layout::REVOCATIONS_SOURCE;
use crate::layout::ReleasePaths;
use crate::model::CapabilityKind;
use crate::model::ExactPackageRef;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageSource;
use crate::model::PackageType;
use crate::package::McpDefinition;
use crate::package::load_package;
use crate::revocation::parse_revocations;

const TRUSTED_ROOT_PATH: &str = "distribution/trusted-root.json";

pub(crate) enum TrustedRootChange {
    Reject,
    AllowReviewedRotation,
}

pub(crate) fn check_release_history(
    repository_root: &Path,
    base_revision: &str,
    trusted_root_change: TrustedRootChange,
) -> Result<(), String> {
    require_revision(repository_root, base_revision)?;
    let range = format!("{base_revision}...HEAD");
    let changed = git_paths(
        repository_root,
        &["diff", "--no-renames", "--name-only", "-z", &range, "--"],
    )?;
    check_changes(
        repository_root,
        base_revision,
        Some("HEAD"),
        &changed,
        trusted_root_change,
    )?;
    println!("release history prevents version replacement and preserves append-only revocations");
    Ok(())
}

/// Compare the working tree to the branch point, including files Git has not staged yet.
pub(crate) fn validate_changed(repository_root: &Path, base_revision: &str) -> Result<(), String> {
    require_revision(repository_root, base_revision)?;
    let mut changed = git_paths(
        repository_root,
        &[
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            "--merge-base",
            base_revision,
            "--",
        ],
    )?;
    changed.extend(git_paths(
        repository_root,
        &[
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            "src",
            "catalog",
            "policy",
            "revocations",
            "templates",
            "distribution",
        ],
    )?);
    let releases = check_changes(
        repository_root,
        base_revision,
        None,
        &changed,
        TrustedRootChange::Reject,
    )?;
    if changed.iter().any(|path| {
        path.starts_with("policy/")
            || path.starts_with("revocations/")
            || path.starts_with("templates/")
    }) {
        println!("shared registry inputs changed; validating the full repository");
        crate::validate::validate_repository(repository_root)?;
        return Ok(());
    }
    crate::validate::validate_selected(repository_root, &releases)
}

fn check_changes(
    repository_root: &Path,
    base_revision: &str,
    target_revision: Option<&str>,
    changed: &BTreeSet<String>,
    trusted_root_change: TrustedRootChange,
) -> Result<Vec<ReleasePaths>, String> {
    let mut releases = BTreeSet::new();
    for path in changed {
        if let Some(release) = ReleasePaths::from_git_path(path)? {
            releases.insert(release);
        }
    }
    let prior_revocations = require_append_only_revocations(repository_root, base_revision)?;
    let mut additions = Vec::new();
    for ReleasePaths { source, catalog } in releases {
        if path_exists_at_revision(repository_root, base_revision, &source)?
            || path_exists_at_revision(repository_root, base_revision, &catalog)?
        {
            if !repository_root.join(&source).exists() && !repository_root.join(&catalog).exists() {
                require_revoked_deletion(repository_root, base_revision, &source, &catalog)?;
                continue;
            }
            if !is_stdio_mode_repair(
                repository_root,
                base_revision,
                target_revision,
                changed,
                &source,
                &catalog,
            )? {
                return Err(format!(
                    "published release '{source}' and '{catalog}' cannot be overwritten; create a new SemVer release"
                ));
            }
        }
        // Historical official plugins can predate localized copy.
        let manifest = crate::validate::read_manifest(&repository_root.join(&catalog))?;
        if prior_revocations
            .iter()
            .any(|revoked| (&revoked.id, &revoked.version) == manifest.identity())
        {
            return Err(format!(
                "{catalog}: a removed, revoked version cannot be reused"
            ));
        }
        if manifest.schema_version != 2 {
            return Err(format!("{catalog}: new releases require schemaVersion 2"));
        }
        if manifest.package_type == PackageType::Plugin
            && manifest.source == PackageSource::Official
            && !manifest
                .overview
                .as_ref()
                .is_some_and(|copy| copy.contains_key("zh-CN"))
        {
            return Err(format!(
                "{catalog}: new official plugins require description and overview in en and zh-CN"
            ));
        }
        additions.push(ReleasePaths { source, catalog });
    }
    if changed.contains(TRUSTED_ROOT_PATH)
        && matches!(trusted_root_change, TrustedRootChange::Reject)
    {
        return Err(
            "trusted root changes require the reviewed trust-root-rotation release path".into(),
        );
    }
    Ok(additions)
}

// A non-executable stdio command cannot pass the Linux publisher. Only allow
// that exact blob to become executable, with no other change to this release.
// Look up its declaration in the base to exclude newly designated commands.
fn is_stdio_mode_repair(
    root: &Path,
    base: &str,
    target: Option<&str>,
    changed: &BTreeSet<String>,
    source: &str,
    catalog: &str,
) -> Result<bool, String> {
    let prefix = format!("{source}/");
    let mut paths = changed.iter().filter(|path| path.starts_with(&prefix));
    let Some(path) = paths.next() else {
        return Ok(false);
    };
    if changed.contains(catalog) || paths.next().is_some() {
        return Ok(false);
    }
    let output = Command::new("git")
        .arg("-C")
        .arg(root)
        .args(["diff", "--raw", "--no-abbrev", "--no-renames", "-z", base])
        .args(target)
        .args(["--", source, catalog])
        .output()
        .map_err(|error| format!("git cannot inspect entry point modes: {error}"))?;
    if !output.status.success() {
        return Err("git cannot inspect entry point modes".into());
    }
    let raw =
        std::str::from_utf8(&output.stdout).map_err(|_| "invalid Git mode diff".to_owned())?;
    let Some((header, name)) = raw.split_once('\0') else {
        return Ok(false);
    };
    let fields = header.split_ascii_whitespace().collect::<Vec<_>>();
    if name != format!("{path}\0")
        || !matches!(fields.as_slice(), [":100644", "100755", old, new, "M"] if old == new)
    {
        return Ok(false);
    }
    let manifest: PackageManifest = read_base_json(root, base, catalog)?;
    manifest.validate()?;
    let relative = &path[prefix.len()..];
    for capability in manifest.capabilities {
        if capability.kind == CapabilityKind::Mcp {
            let definition = read_base_json(root, base, &format!("{prefix}{}", capability.path))?;
            if matches!(definition, McpDefinition::Stdio { schema_version: 1, command, .. } if command.as_str() == relative)
            {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

fn require_revision(repository_root: &Path, revision: &str) -> Result<(), String> {
    let object = format!("{revision}^{{commit}}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["cat-file", "-e", &object])
        .output()
        .map_err(|error| format!("git cannot verify base revision: {error}"))?;
    if output.status.success() {
        Ok(())
    } else {
        Err("base revision is unavailable; fetch full PR history before checking".into())
    }
}

fn git_paths(repository_root: &Path, arguments: &[&str]) -> Result<BTreeSet<String>, String> {
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(arguments)
        .output()
        .map_err(|error| format!("git cannot inspect release changes: {error}"))?;
    if !output.status.success() {
        return Err("git cannot inspect release changes".into());
    }
    output
        .stdout
        .split(|byte| *byte == 0)
        .filter(|path| !path.is_empty())
        .map(|path| {
            std::str::from_utf8(path)
                .map(str::to_owned)
                .map_err(|_| "changed path is not portable UTF-8".to_owned())
        })
        .collect()
}

fn read_base_json<T: serde::de::DeserializeOwned>(
    repository_root: &Path,
    base_revision: &str,
    path: &str,
) -> Result<T, String> {
    let object = format!("{base_revision}:{path}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["show", &object])
        .output()
        .map_err(|error| format!("git cannot read '{path}': {error}"))?;
    if !output.status.success() {
        return Err(format!("'{path}' is unavailable at the base revision"));
    }
    serde_json::from_slice(&output.stdout).map_err(|error| format!("invalid '{path}': {error}"))
}

fn require_revoked_deletion(
    repository_root: &Path,
    base_revision: &str,
    version_root: &str,
    catalog_manifest: &str,
) -> Result<(), String> {
    let manifest: PackageManifest =
        read_base_json(repository_root, base_revision, catalog_manifest)?;
    manifest
        .validate()
        .map_err(|error| format!("published catalog manifest is invalid: {error}"))?;
    let package_root =
        materialize_package_at_revision(repository_root, base_revision, version_root)?;
    let snapshot = load_package(package_root.path(), &manifest)?;
    let package = ExactPackageRef {
        id: manifest.id,
        version: manifest.version,
        digest: snapshot.digest,
    };
    let revoked = crate::revocation::read_revocations(&repository_root.join(REVOCATIONS_SOURCE))?;
    if revoked.contains(&package) {
        Ok(())
    } else {
        Err(format!(
            "{}@{} with digest {} must be revoked before its published source can be deleted",
            package.id, package.version, package.digest
        ))
    }
}

fn materialize_package_at_revision(
    repository_root: &Path,
    base_revision: &str,
    version_root: &str,
) -> Result<tempfile::TempDir, String> {
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args([
            "ls-tree",
            "-r",
            "-z",
            "--full-tree",
            base_revision,
            "--",
            version_root,
        ])
        .output()
        .map_err(|error| format!("git cannot list published package files: {error}"))?;
    if !output.status.success() {
        return Err(format!(
            "published package source '{version_root}' is unavailable at the base revision"
        ));
    }
    let package_root = tempfile::TempDir::new()
        .map_err(|error| format!("package history staging directory cannot be created: {error}"))?;
    let prefix = format!("{version_root}/");
    let mut file_count = 0_u64;
    for record in output
        .stdout
        .split(|byte| *byte == 0)
        .filter(|record| !record.is_empty())
    {
        let separator = record
            .iter()
            .position(|byte| *byte == b'\t')
            .ok_or_else(|| "git returned a malformed package tree entry".to_owned())?;
        let header = std::str::from_utf8(&record[..separator])
            .map_err(|_| "git returned a non-UTF-8 package tree entry".to_owned())?;
        let path = std::str::from_utf8(&record[separator + 1..])
            .map_err(|_| "published package path is not portable UTF-8".to_owned())?;
        let mut fields = header.split_whitespace();
        let mode = fields
            .next()
            .ok_or_else(|| "git returned a malformed package tree mode".to_owned())?;
        let object_type = fields
            .next()
            .ok_or_else(|| "git returned a malformed package tree type".to_owned())?;
        if fields.next().is_none() || object_type != "blob" {
            return Err(format!(
                "published package tree entry '{path}' is not a regular file"
            ));
        }
        if !matches!(mode, "100644" | "100755") {
            return Err(format!(
                "published package tree entry '{path}' has unsupported mode {mode}"
            ));
        }
        let relative = path.strip_prefix(&prefix).ok_or_else(|| {
            format!("published package tree entry '{path}' is outside '{version_root}'")
        })?;
        let relative = PackagePath::new(relative.to_owned())?;
        let destination = package_root.path().join(relative.as_str());
        if let Some(parent) = destination.parent() {
            fs::create_dir_all(parent)
                .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
        }
        let object = format!("{base_revision}:{path}");
        let file = Command::new("git")
            .arg("-C")
            .arg(repository_root)
            .args(["show", &object])
            .output()
            .map_err(|error| format!("git cannot read published package file '{path}': {error}"))?;
        if !file.status.success() {
            return Err(format!(
                "published package file '{path}' is unavailable at the base revision"
            ));
        }
        let mut handle = fs::File::create(&destination)
            .map_err(|error| format!("{} cannot be created: {error}", destination.display()))?;
        handle
            .write_all(&file.stdout)
            .map_err(|error| format!("{} cannot be written: {error}", destination.display()))?;
        #[cfg(unix)]
        if mode == "100755" {
            use std::os::unix::fs::PermissionsExt;

            fs::set_permissions(&destination, fs::Permissions::from_mode(0o755)).map_err(
                |error| {
                    format!(
                        "{} permissions cannot be restored: {error}",
                        destination.display()
                    )
                },
            )?;
        }
        file_count += 1;
    }
    if file_count == 0 {
        return Err(format!(
            "published package source '{version_root}' contains no regular files"
        ));
    }
    Ok(package_root)
}

fn path_exists_at_revision(
    repository_root: &Path,
    revision: &str,
    path: &str,
) -> Result<bool, String> {
    let object = format!("{revision}:{path}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["cat-file", "-e", &object])
        .output()
        .map_err(|error| format!("git cannot inspect published version history: {error}"))?;
    Ok(output.status.success())
}

fn require_append_only_revocations(
    repository_root: &Path,
    base_revision: &str,
) -> Result<BTreeSet<ExactPackageRef>, String> {
    let object = format!("{base_revision}:{REVOCATIONS_SOURCE}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["show", &object])
        .output()
        .map_err(|error| format!("git cannot read prior revocations: {error}"))?;
    if !output.status.success() {
        return Err("prior revocations source is unavailable".into());
    }
    let previous = parse_revocations(&output.stdout)?;
    let current = crate::revocation::read_revocations(&repository_root.join(REVOCATIONS_SOURCE))?;
    if !previous.is_subset(&current) {
        return Err(
            "revocations are append-only and an existing exact tombstone was removed".into(),
        );
    }
    Ok(previous)
}

#[cfg(test)]
#[path = "history_tests.rs"]
mod tests;
