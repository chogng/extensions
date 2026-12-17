use std::collections::BTreeSet;
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::Path;
use std::process::Command;
use std::process::Stdio;

use sha2::{Digest, Sha256};

use crate::layout::REVOCATIONS_SOURCE;
use crate::layout::ReleasePaths;
use crate::model::ExactPackageRef;
use crate::model::PackageManifest;
use crate::model::PackagePath;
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
        &changed,
        &revocations_at_revision(repository_root, "HEAD")?,
        trusted_root_change,
    )?;
    println!("validated release history and revocations");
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
        &changed,
        &crate::revocation::read_revocations(&repository_root.join(REVOCATIONS_SOURCE))?,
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
    changed: &BTreeSet<String>,
    current: &BTreeSet<ExactPackageRef>,
    trusted_root_change: TrustedRootChange,
) -> Result<Vec<ReleasePaths>, String> {
    for archive_policy in [
        "policy/archived-releases.sha256",
        "policy/agent-plugins-archive.sha256",
    ] {
        if changed.contains(archive_policy)
            && path_exists_at_revision(repository_root, base_revision, archive_policy)?
        {
            return Err("the historical archive index is read-only".into());
        }
    }
    let mut releases = BTreeSet::new();
    for path in changed {
        if let Some(release) = ReleasePaths::from_git_path(path)? {
            releases.insert(release);
        }
    }
    let prior_revocations = revocations_at_revision(repository_root, base_revision)?;
    let removed: BTreeSet<_> = prior_revocations.difference(current).collect();
    let mut unrevoked = BTreeSet::new();
    let mut additions = Vec::new();
    for ReleasePaths { source, catalog } in releases {
        let exists_in_base = path_exists_at_revision(repository_root, base_revision, &source)?
            || path_exists_at_revision(repository_root, base_revision, &catalog)?;
        if exists_in_base {
            if !repository_root.join(&source).exists() && !repository_root.join(&catalog).exists() {
                let package = deleted_package(repository_root, base_revision, &source, &catalog)?;
                if !current.contains(&package) {
                    unrevoked.insert(package);
                }
                continue;
            }
            return Err(format!(
                "published release '{source}' cannot be overwritten. Create a new SemVer release"
            ));
        }
        if repository_root.join(&catalog).exists() {
            return Err(format!(
                "{catalog}: archived catalogs are read-only. New versions require plugin.json"
            ));
        }
        let path = repository_root.join(&source).join("plugin.json");
        crate::agent::check_new_source(&crate::validate::read_regular(&path, 1024 * 1024)?)
            .map_err(|e| format!("{source}: {e}"))?;
        let manifest = crate::validate::read_manifest(&path)?;
        if prior_revocations
            .iter()
            .any(|revoked| (&revoked.id, &revoked.version) == manifest.identity())
        {
            return Err(format!(
                "{source}: a removed, revoked version cannot be reused"
            ));
        }
        additions.push(ReleasePaths { source, catalog });
    }
    if !is_syntax_migration(&removed, &unrevoked) {
        if !removed.is_empty() {
            return Err(
                "revocations are append-only and an existing exact tombstone was removed".into(),
            );
        }
        if let Some(package) = unrevoked.first() {
            return Err(format!(
                "{}@{} with digest {} must be revoked before its published source can be deleted",
                package.id, package.version, package.digest
            ));
        }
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

/// A version is immutable once submitted. Rebuilding it must retain the same UTC date.
pub(crate) fn release_date(root: &Path, revision: &str, path: &str) -> Result<String, String> {
    let output = Command::new("git")
        .arg("-C")
        .arg(root)
        .args(["log", "-1", "--format=%ct", revision, "--", path])
        .output()
        .map_err(|e| format!("cannot read plugin submission date: {e}"))?;
    let timestamp = if output.status.success() && !output.stdout.is_empty() {
        let seconds = String::from_utf8_lossy(&output.stdout)
            .trim()
            .parse::<i64>()
            .map_err(|e| format!("invalid plugin commit time: {e}"))?;
        jiff::Timestamp::from_second(seconds).map_err(|e| e.to_string())?
    } else if output.status.success() || !root.ancestors().any(|p| p.join(".git").exists()) {
        // Local templates and new, untracked manifests have no commit yet.
        jiff::Timestamp::now()
    } else {
        return Err(format!(
            "cannot read plugin submission date: {}",
            String::from_utf8_lossy(&output.stderr)
        ));
    };
    Ok(timestamp
        .to_zoned(jiff::tz::TimeZone::UTC)
        .date()
        .to_string())
}

fn deleted_package(
    repository_root: &Path,
    base_revision: &str,
    version_root: &str,
    catalog_manifest: &str,
) -> Result<ExactPackageRef, String> {
    let package_root =
        materialize_package_at_revision(repository_root, base_revision, version_root)?;
    let manifest: PackageManifest =
        if path_exists_at_revision(repository_root, base_revision, catalog_manifest)? {
            read_base_json(repository_root, base_revision, catalog_manifest)?
        } else {
            let root = package_root.path();
            let path = root.join("plugin.json");
            let mut bytes = fs::read(&path).map_err(|e| e.to_string())?;
            let date = || {
                release_date(
                    repository_root,
                    base_revision,
                    &format!("{version_root}/plugin.json"),
                )
            };
            // A deleted plugin may also have lost its owner registration. Rebuild
            // the published files using the policy from the same revision.
            let value: serde_json::Value =
                serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
            if value.get("id").is_some() && value.get("$schema").is_none() {
                let owners: serde_json::Value =
                    read_base_json(repository_root, base_revision, "policy/plugin-owners.json")?;
                let compiled =
                    crate::agent::compile_with_owners(&bytes, Some(&date()?), &owners.to_string())?
                        .ok_or("expected a flat plugin manifest")?;
                bytes = compiled.plugin;
                fs::write(path, &bytes).map_err(|e| e.to_string())?;
                if let Some(listing) = compiled.listing {
                    let mut view: serde_json::Value =
                        serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
                    view["extensions"][crate::agent::NAMESPACE] = listing;
                    bytes = serde_json::to_vec(&view).map_err(|e| e.to_string())?;
                }
                if let Some(mcp) = compiled.mcp {
                    fs::write(root.join("mcp.json"), mcp).map_err(|e| e.to_string())?;
                }
                for (name, data) in compiled.connectors {
                    let file = root.join(name.as_str());
                    fs::create_dir_all(file.parent().unwrap()).map_err(|e| e.to_string())?;
                    fs::write(file, data).map_err(|e| e.to_string())?;
                }
            }
            crate::agent::parse(root, &bytes, date)?
        };
    manifest.validate()?;
    let snapshot = load_package(package_root.path(), &manifest)?;
    Ok(ExactPackageRef {
        id: manifest.id,
        version: manifest.version,
        digest: snapshot.digest,
    })
}

// Pin the entire pre-release syntax migration. Any extra removal or different
// payload must still satisfy the normal append-only and exact revocation rules.
fn is_syntax_migration(
    removed: &BTreeSet<&ExactPackageRef>,
    deleted: &BTreeSet<ExactPackageRef>,
) -> bool {
    if removed.len() != 114 || deleted.len() != 38 {
        return false;
    }
    let mut hash = Sha256::new();
    for package in removed.iter().copied().chain(deleted) {
        hash.update(format!(
            "{}@{} {}\n",
            package.id, package.version, package.digest
        ));
    }
    format!("{:x}", hash.finalize())
        == "93391c7f041802ea9840913b10040d7998ac694b6adb871361909dc3f6262bfa"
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
    // A language runtime can contain thousands of files. Read the exact blob IDs
    // returned by ls-tree through one Git process per retired release.
    let mut batch = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["cat-file", "--batch"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|e| format!("git cannot open published blobs: {e}"))?;
    let mut input = batch.stdin.take().expect("piped stdin");
    let mut output_blobs = BufReader::new(batch.stdout.take().expect("piped stdout"));
    let result = restore_tree(
        &output.stdout,
        &prefix,
        package_root.path(),
        &mut input,
        &mut output_blobs,
    );
    drop(input);
    drop(output_blobs);
    let status = batch.wait().map_err(|e| e.to_string())?;
    result?;
    if !status.success() {
        return Err("git cannot read published blobs".into());
    }
    Ok(package_root)
}

fn copy_git_blob(
    input: &mut impl Write,
    output_blobs: &mut impl BufRead,
    oid: &str,
    destination: &Path,
) -> std::io::Result<()> {
    writeln!(input, "{oid}")?;
    let mut header = String::new();
    output_blobs.read_line(&mut header)?;
    let size = header
        .trim_end()
        .strip_prefix(&format!("{oid} blob "))
        .and_then(|size| size.parse::<u64>().ok())
        .ok_or_else(|| std::io::Error::other("invalid Git blob header"))?;
    let mut handle = fs::File::create(destination)?;
    let copied = std::io::copy(&mut output_blobs.take(size), &mut handle)?;
    let mut delimiter = [0];
    output_blobs.read_exact(&mut delimiter)?;
    if copied != size || delimiter[0] != b'\n' {
        return Err(std::io::Error::other("incomplete Git blob"));
    }
    Ok(())
}

fn restore_tree(
    tree: &[u8],
    prefix: &str,
    package_root: &Path,
    input: &mut impl Write,
    output_blobs: &mut impl BufRead,
) -> Result<(), String> {
    let version_root = prefix.trim_end_matches('/');

    let mut file_count = 0_u64;
    for record in tree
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
        let oid = fields.next().ok_or("missing Git object ID")?;
        if object_type != "blob" {
            return Err(format!(
                "published package tree entry '{path}' is not a regular file"
            ));
        }
        if !matches!(mode, "100644" | "100755") {
            return Err(format!(
                "published package tree entry '{path}' has unsupported mode {mode}"
            ));
        }
        let relative = path.strip_prefix(prefix).ok_or_else(|| {
            format!("published package tree entry '{path}' is outside '{version_root}'")
        })?;
        let relative = PackagePath::new(relative.to_owned())?;
        let destination = package_root.join(relative.as_str());
        if let Some(parent) = destination.parent() {
            fs::create_dir_all(parent)
                .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
        }
        copy_git_blob(input, output_blobs, oid, &destination)
            .map_err(|e| format!("cannot restore published file '{path}': {e}"))?;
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
    Ok(())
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

fn revocations_at_revision(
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
    parse_revocations(&output.stdout)
}

#[cfg(test)]
#[path = "history_tests.rs"]
mod tests;
