use std::collections::BTreeSet;
use std::fs;
use std::io::Write;
use std::path::Component;
use std::path::Path;
use std::process::Command;

use crate::layout::REVOCATIONS_SOURCE;
use crate::layout::RepositoryLayout;
use crate::model::ExactPackageRef;
use crate::model::PackageManifest;
use crate::model::PackagePath;
use crate::model::PackageType;
use crate::model::PackageVersion;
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
    let changed = changed_paths(repository_root, base_revision)?;
    let mut changed_version_roots = BTreeSet::new();
    let mut changed_catalog_manifests = BTreeSet::new();
    for path in &changed {
        if let Some(version_root) = package_version_root(path)? {
            changed_version_roots.insert(version_root);
        }
        if let Some(catalog_manifest) = catalog_manifest_path(path)? {
            changed_catalog_manifests.insert(catalog_manifest);
        }
    }
    for version_root in changed_version_roots {
        if path_exists_at_revision(repository_root, base_revision, &version_root)? {
            if repository_root.join(&version_root).exists() {
                return Err(format!(
                    "published package version '{version_root}' cannot be overwritten; create a new SemVer directory"
                ));
            }
            let catalog_manifest = catalog_manifest_for_version_root(&version_root)?;
            require_revoked_deletion(
                repository_root,
                base_revision,
                &version_root,
                &catalog_manifest,
            )?;
        }
    }
    for catalog_manifest in changed_catalog_manifests {
        if path_exists_at_revision(repository_root, base_revision, &catalog_manifest)? {
            if repository_root.join(&catalog_manifest).exists() {
                return Err(format!(
                    "published catalog manifest '{catalog_manifest}' cannot be overwritten; create a new SemVer release"
                ));
            }
            let version_root = version_root_for_catalog_manifest(&catalog_manifest)?;
            require_revoked_deletion(
                repository_root,
                base_revision,
                &version_root,
                &catalog_manifest,
            )?;
        }
    }
    if changed.contains(TRUSTED_ROOT_PATH)
        && matches!(trusted_root_change, TrustedRootChange::Reject)
    {
        return Err(
            "trusted root changes require the reviewed trust-root-rotation release path".into(),
        );
    }
    require_append_only_revocations(repository_root, base_revision)?;
    println!("release history prevents version replacement and preserves append-only revocations");
    Ok(())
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

fn changed_paths(repository_root: &Path, base_revision: &str) -> Result<BTreeSet<String>, String> {
    let range = format!("{base_revision}...HEAD");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["diff", "--name-only", "-z", &range, "--"])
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

fn package_version_root(path: &str) -> Result<Option<String>, String> {
    let components = Path::new(path).components().collect::<Vec<_>>();
    if !matches!(components.first(), Some(Component::Normal(value)) if value.to_str() == Some("src"))
    {
        return Ok(None);
    }
    let family = components.get(1).and_then(|component| match component {
        Component::Normal(value) => value.to_str(),
        _ => None,
    });
    if !family.is_some_and(|value| PackageType::from_family_directory(value).is_some()) {
        return Ok(None);
    }
    if components.len() == 3
        && matches!(components.get(2), Some(Component::Normal(value)) if *value == "README.md")
    {
        return Ok(None);
    }
    if components.len() < 4 {
        return Err(format!(
            "package change '{path}' is outside a package version directory"
        ));
    }
    let segments = components[..4]
        .iter()
        .map(|component| match component {
            Component::Normal(value) => value
                .to_str()
                .map(str::to_owned)
                .ok_or_else(|| "package path is not portable UTF-8".to_owned()),
            _ => Err("package path is not canonical".to_owned()),
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok(Some(segments.join("/")))
}

fn catalog_manifest_path(path: &str) -> Result<Option<String>, String> {
    let components = Path::new(path).components().collect::<Vec<_>>();
    if !matches!(components.first(), Some(Component::Normal(value)) if value.to_str() == Some("catalog"))
    {
        return Ok(None);
    }
    let source_root = components.get(1).and_then(|component| match component {
        Component::Normal(value) => value.to_str(),
        _ => None,
    });
    if components.len() != 4
        || !source_root.is_some_and(|value| PackageType::from_family_directory(value).is_some())
        || !matches!(components.last(), Some(Component::Normal(value)) if value.to_str().is_some_and(|value| value.ends_with(".json")))
    {
        return Err(format!(
            "catalog change '{path}' must be catalog/<plugins|skills|mcp|languages|themes>/<package>/<version>.json"
        ));
    }
    Ok(Some(path.to_owned()))
}

fn catalog_manifest_for_version_root(version_root: &str) -> Result<String, String> {
    let components = Path::new(version_root)
        .components()
        .map(|component| match component {
            Component::Normal(value) => value
                .to_str()
                .map(str::to_owned)
                .ok_or_else(|| "package path is not portable UTF-8".to_owned()),
            _ => Err("package path is not canonical".to_owned()),
        })
        .collect::<Result<Vec<_>, _>>()?;
    if components.len() != 4 || components[0] != "src" {
        return Err(format!("package version root '{version_root}' is invalid"));
    }
    let package_type = PackageType::from_family_directory(&components[1])
        .ok_or_else(|| format!("package version root '{version_root}' has an unknown family"))?;
    let version = PackageVersion::new(&components[3])?;
    Ok(RepositoryLayout::catalog_relative(
        package_type,
        &components[2],
        &version,
    ))
}

fn version_root_for_catalog_manifest(catalog_manifest: &str) -> Result<String, String> {
    let components = Path::new(catalog_manifest)
        .components()
        .map(|component| match component {
            Component::Normal(value) => value
                .to_str()
                .map(str::to_owned)
                .ok_or_else(|| "package path is not portable UTF-8".to_owned()),
            _ => Err("package path is not canonical".to_owned()),
        })
        .collect::<Result<Vec<_>, _>>()?;
    if components.len() != 4 || components[0] != "catalog" {
        return Err(format!(
            "catalog manifest '{catalog_manifest}' does not identify a package version"
        ));
    }
    let package_type = PackageType::from_family_directory(&components[1])
        .ok_or_else(|| format!("catalog manifest '{catalog_manifest}' has an unknown family"))?;
    let version = components[3]
        .strip_suffix(".json")
        .ok_or_else(|| format!("catalog manifest '{catalog_manifest}' has no JSON suffix"))?;
    let version = PackageVersion::new(version)?;
    Ok(format!(
        "src/{}/{}/{}",
        package_type.family_directory(),
        components[2],
        version
    ))
}

fn require_revoked_deletion(
    repository_root: &Path,
    base_revision: &str,
    version_root: &str,
    catalog_manifest: &str,
) -> Result<(), String> {
    let object = format!("{base_revision}:{catalog_manifest}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["show", &object])
        .output()
        .map_err(|error| format!("git cannot read published catalog manifest: {error}"))?;
    if !output.status.success() {
        return Err(format!(
            "published catalog manifest '{catalog_manifest}' is unavailable at the base revision"
        ));
    }
    let manifest: PackageManifest = serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("published catalog manifest is invalid: {error}"))?;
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
) -> Result<(), String> {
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
    Ok(())
}

#[cfg(test)]
#[path = "history_tests.rs"]
mod tests;
