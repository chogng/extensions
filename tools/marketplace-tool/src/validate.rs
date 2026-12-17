use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fs;
use std::path::Path;
use std::path::PathBuf;
use std::thread;

use crate::language_index::LANGUAGE_INDEX_TARGET;
use crate::layout::REVOCATIONS_TARGET;
use crate::layout::ReleasePaths;
use crate::model::PackageId;
use crate::model::PackageManifest;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::Submission;
use crate::package::load_package;
use crate::revocation::validate_revocation_source;

// Editorial order belongs to the registry, outside the immutable version manifests.
fn apply_recommendations(contents: &str, submissions: &mut [Submission]) -> Result<(), String> {
    let mut ranks = BTreeMap::new();
    for id in contents
        .lines()
        .map(str::trim)
        .filter(|s| !s.is_empty() && !s.starts_with('#'))
    {
        let id = PackageId::new(id)?;
        let rank = u32::try_from(ranks.len() + 1).map_err(|_| "too many recommendations")?;
        if ranks.insert(id.clone(), rank).is_some() {
            return Err(format!("duplicate recommendation '{id}'"));
        }
    }
    for submission in submissions.iter_mut().rev() {
        if submission.revoked || submission.unlisted {
            continue;
        }
        if let Some(rank) = ranks.remove(&submission.manifest.id) {
            if submission.manifest.overview.is_none() {
                return Err(format!(
                    "recommended package '{}' needs a localized listing",
                    submission.manifest.id
                ));
            }
            submission.recommendation_rank = Some(rank);
        }
    }
    if let Some(id) = ranks.keys().next() {
        return Err(format!("unknown or unavailable recommendation '{id}'"));
    }
    Ok(())
}

const ARCHIVE_INDEX: &str = include_str!("../../../policy/archived-releases.sha256");
const MAX_CATALOG_MANIFEST_BYTES: u64 = 1024 * 1024;

/// Discovery and signed targets use the same validated revocation snapshot.
pub(crate) struct ValidatedRepository {
    pub(crate) submissions: Vec<Submission>,
    pub(crate) registry_targets: [(&'static str, Vec<u8>); 2],
}

pub(crate) fn validate_repository(repository_root: &Path) -> Result<ValidatedRepository, String> {
    let repository_root = repository_root
        .canonicalize()
        .map_err(|error| format!("repository root is unavailable: {error}"))?;
    let allowed_publishers = read_allowed_publishers(&repository_root)?;
    let mut catalogs = BTreeSet::new();
    if repository_root
        .join("catalog")
        .try_exists()
        .map_err(|e| e.to_string())?
    {
        collect_catalog_files(&repository_root.join("catalog"), &mut catalogs)?;
    }
    let mut submissions = Vec::new();
    let templates = repository_root.join("templates");
    validate_template(&templates.join("plugin/package"), PackageType::Plugin)?;
    validate_template(&templates.join("skill/package"), PackageType::Skill)?;
    for asset in [
        PackageType::Language,
        PackageType::Editor,
        PackageType::Theme,
        PackageType::Localization,
    ] {
        let example = templates.join("plugin/examples").join(asset.to_string());
        let manifest = validate_template(&example, PackageType::Plugin)?;
        if !manifest
            .capabilities
            .iter()
            .any(|cap| cap.asset_type() == Some(asset))
        {
            return Err(format!(
                "{} must include a {asset} asset",
                example.display()
            ));
        }
    }
    for package_type in PackageType::all() {
        let source_root = repository_root
            .join("src")
            .join(package_type.family_directory());
        if !source_root.exists() {
            continue;
        }
        let metadata = fs::symlink_metadata(&source_root)
            .map_err(|error| format!("{} cannot be inspected: {error}", source_root.display()))?;
        if metadata.file_type().is_symlink() || !metadata.is_dir() {
            return Err(format!(
                "{} must be a real package source directory",
                source_root.display()
            ));
        }
        for package_root in child_directories(&source_root, true)? {
            let package_name = filename(&package_root)?;
            for version_root in child_directories(&package_root, false)? {
                let version = PackageVersion::new(filename(&version_root)?)?;
                let paths = ReleasePaths::new(package_type, package_name, &version);
                let catalog_path = repository_root.join(&paths.catalog);
                catalogs.remove(&catalog_path);
                // Five pre-migration submissions never reached the signed registry.
                // Their replacements ship exclusively as Agent Plugins.
                if ARCHIVE_INDEX.lines().any(|entry| {
                    entry.strip_prefix("unpublished  ") == Some(paths.catalog.as_str())
                }) {
                    continue;
                }
                let release = validate_release(&repository_root, &paths, &allowed_publishers)?;
                submissions.push(release);
            }
        }
    }

    if let Some(orphan) = catalogs.first() {
        return Err(format!(
            "{} has no matching package version",
            orphan.display()
        ));
    }
    submissions.sort_by(|left, right| left.manifest.identity().cmp(&right.manifest.identity()));
    if let Some(pair) = submissions
        .windows(2)
        .find(|pair| pair[0].manifest.identity() == pair[1].manifest.identity())
    {
        let (id, version) = pair[0].manifest.identity();
        return Err(format!(
            "package identity {id}@{version} is duplicated across package types"
        ));
    }
    let revocations = validate_revocation_source(&repository_root, &mut submissions)?;
    let policy = repository_root.join("policy/unlisted-packages.txt");
    if policy.try_exists().map_err(|error| error.to_string())? {
        let mut unlisted = BTreeSet::new();
        let contents = fs::read_to_string(policy).map_err(|error| error.to_string())?;
        for id in contents
            .lines()
            .map(str::trim)
            .filter(|s| !s.is_empty() && !s.starts_with('#'))
        {
            let id = PackageId::new(id)?;
            if !submissions.iter().any(|release| release.manifest.id == id) {
                return Err(format!("unknown unlisted package '{id}'"));
            }
            if !unlisted.insert(id.clone()) {
                return Err(format!("unlisted package '{id}' is duplicated"));
            }
        }
        for submission in &mut submissions {
            submission.unlisted = unlisted.contains(&submission.manifest.id);
        }
    }
    let recommendations = repository_root.join("policy/recommended-packages.txt");
    if recommendations
        .try_exists()
        .map_err(|error| error.to_string())?
    {
        let contents = fs::read_to_string(recommendations).map_err(|error| error.to_string())?;
        apply_recommendations(&contents, &mut submissions)?;
    }
    let language_index = crate::language_index::language_index_bytes(&submissions)?;
    println!(
        "validated product-independent templates and {} published package submission(s)",
        submissions.len()
    );
    Ok(ValidatedRepository {
        submissions,
        registry_targets: [
            (LANGUAGE_INDEX_TARGET, language_index),
            (REVOCATIONS_TARGET, revocations),
        ],
    })
}

/// Only full validation can produce a ValidatedRepository for the publisher.
pub(crate) fn validate_selected(root: &Path, releases: &[ReleasePaths]) -> Result<(), String> {
    if releases.is_empty() {
        println!("no changed package versions to validate");
        return Ok(());
    }
    let publishers = read_allowed_publishers(root)?;
    let check = |paths: &ReleasePaths| {
        // Scoped checks skip the directory walks that normally reject symlink parents.
        check_parents(root, &paths.source)?;
        check_parents(root, &paths.catalog)?;
        let submission = validate_release(root, paths, &publishers)?;
        check_other_families(root, &submission.manifest)?;
        Ok::<_, String>(submission)
    };

    // Share one compiled validator. Bound concurrent scans and report every failed release.
    let workers = thread::available_parallelism()
        .map_or(1, usize::from)
        .min(8);
    let mut submissions = Vec::new();
    let mut errors = Vec::new();
    for batch in releases.chunks(workers) {
        thread::scope(|scope| {
            let jobs: Vec<_> = batch
                .iter()
                .map(|paths| scope.spawn(|| check(paths)))
                .collect();
            for (paths, job) in batch.iter().zip(jobs) {
                match job.join().expect("package validator panicked") {
                    Ok(submission) => submissions.push(submission),
                    Err(error) => errors.push(format!("{}: {error}", paths.source)),
                }
            }
        });
    }
    if !errors.is_empty() {
        return Err(errors.join("\n"));
    }
    validate_revocation_source(root, &mut submissions)?;
    crate::language_index::language_index_bytes(&submissions)?;
    println!(
        "validated {} selected package version(s)",
        submissions.len()
    );
    Ok(())
}

fn check_parents(root: &Path, relative: &str) -> Result<(), String> {
    let mut path = root.to_owned();
    for part in Path::new(relative).parent().unwrap() {
        path.push(part);
        match fs::symlink_metadata(&path) {
            Ok(metadata) if metadata.is_dir() => (),
            Ok(_) => return Err(format!("{} must be a real directory", path.display())),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => break,
            Err(error) => return Err(format!("{} cannot be inspected: {error}", path.display())),
        }
    }
    Ok(())
}

// ZIP paths omit the family. Only a namesake at the same version can collide.
pub(crate) fn check_other_families(root: &Path, manifest: &PackageManifest) -> Result<(), String> {
    for kind in PackageType::all() {
        if kind == manifest.package_type {
            continue;
        }
        let other = ReleasePaths::new(kind, manifest.id.name(), &manifest.version);
        check_parents(root, &format!("{}/plugin.json", other.source))?;
        check_parents(root, &other.catalog)?;
        let path = manifest_path(root, &other)?;
        if path
            .try_exists()
            .map_err(|error| format!("{}: {error}", path.display()))?
            && read_manifest(&path)?.identity() == manifest.identity()
        {
            return Err(format!(
                "package identity {}@{} is duplicated across package types",
                manifest.id, manifest.version
            ));
        }
    }
    Ok(())
}

fn manifest_path(root: &Path, paths: &ReleasePaths) -> Result<PathBuf, String> {
    let path = root.join(&paths.source).join("plugin.json");
    let archive = root.join(&paths.catalog);
    if archive.try_exists().map_err(|e| e.to_string())? {
        if path.try_exists().map_err(|e| e.to_string())? {
            return Err(format!(
                "{} cannot also have an archived catalog",
                path.display()
            ));
        }
        return Ok(archive);
    }
    Ok(path)
}

fn validate_release(
    root: &Path,
    paths: &ReleasePaths,
    publishers: &BTreeMap<String, Option<String>>,
) -> Result<Submission, String> {
    check_parents(root, &format!("{}/plugin.json", paths.source))?;
    let path = manifest_path(root, paths)?;
    let manifest = read_manifest(&path)?;
    let expected = ReleasePaths::new(manifest.package_type, manifest.id.name(), &manifest.version);
    if &expected != paths {
        return Err(format!(
            "{}: packageType and identity {}@{} require {}",
            path.display(),
            manifest.id,
            manifest.version,
            expected.source
        ));
    }
    let publisher = manifest.id.publisher();
    let required = publishers
        .get(publisher)
        .ok_or_else(|| format!("publisher namespace '{publisher}' is not allowed"))?;
    if let Some(developer) = required {
        if manifest.developer.as_ref() != Some(developer) {
            return Err(format!(
                "publisher '{publisher}' requires developer '{developer}'"
            ));
        }
    } else if let Some(developer) = &manifest.developer
        && publishers
            .values()
            .flatten()
            .any(|reserved| reserved == developer)
    {
        return Err(format!(
            "developer '{developer}' must use its reserved publisher namespace"
        ));
    }
    let version_root = root.join(&paths.source);
    let snapshot = load_package(&version_root, &manifest)
        .map_err(|error| format!("{}: {error}", paths.source))?;
    let identity = format!("{}@{} ", manifest.id, manifest.version);
    if let Some(record) = crate::agent::ARCHIVES
        .lines()
        .find(|line| line.starts_with(&identity))
    {
        if !record.ends_with(&format!(" {}", snapshot.digest)) {
            return Err(format!("{}: archived release bytes changed", paths.source));
        }
    } else if path.file_name().is_some_and(|file| file == "plugin.json") {
        crate::agent::check_new_source(&read_regular(&path, MAX_CATALOG_MANIFEST_BYTES)?)
            .map_err(|err| format!("{}: {err}", path.display()))?;
    }
    if path == root.join(&paths.catalog) {
        use sha2::{Digest, Sha256};
        // Each archive entry pins SHA-256(catalog bytes || canonical payload digest).
        let mut hash = Sha256::new();
        hash.update(read_regular(&path, MAX_CATALOG_MANIFEST_BYTES)?);
        hash.update(snapshot.digest.to_string());
        let seal = format!("{:x}  {}", hash.finalize(), paths.catalog);
        if !ARCHIVE_INDEX.lines().any(|entry| entry == seal) {
            return Err(format!(
                "{} is not an immutable archive. New releases require plugin.json",
                paths.catalog
            ));
        }
    }
    println!(
        "validated {} {}@{} {} ({} files, {} bytes; {} consumer adapter(s))",
        manifest.package_type,
        manifest.id,
        manifest.version,
        snapshot.digest,
        snapshot.stats.file_count,
        snapshot.stats.total_bytes,
        manifest.consumers.len()
    );
    Ok(Submission {
        root: version_root,
        revoked: false,
        unlisted: false,
        recommendation_rank: None,
        manifest,
        snapshot,
    })
}

fn validate_template(root: &Path, expected_type: PackageType) -> Result<PackageManifest, String> {
    if root.join("catalog.json").exists() {
        return Err(format!("{} must use plugin.json only", root.display()));
    }
    let manifest = read_manifest(&root.join("plugin.json"))?;
    if manifest.package_type != expected_type {
        return Err(format!(
            "{} must declare packageType '{expected_type}'",
            root.display()
        ));
    }
    load_package(root, &manifest)?;
    Ok(manifest)
}

pub(crate) fn read_regular(path: &Path, limit: u64) -> Result<Vec<u8>, String> {
    let metadata = fs::symlink_metadata(path)
        .map_err(|error| format!("{} is required: {error}", path.display()))?;
    if metadata.file_type().is_symlink() || !metadata.is_file() || metadata.len() > limit {
        return Err(format!(
            "{} must be a regular file up to {limit} bytes",
            path.display()
        ));
    }
    fs::read(path).map_err(|error| format!("{} cannot be read: {error}", path.display()))
}

pub(crate) fn read_manifest(path: &Path) -> Result<PackageManifest, String> {
    let bytes = read_regular(path, MAX_CATALOG_MANIFEST_BYTES)?;
    if path.file_name().is_some_and(|name| name == "plugin.json") {
        let manifest = crate::agent::parse(path.parent().unwrap(), &bytes, || {
            crate::history::release_date(path.parent().unwrap(), "HEAD", "plugin.json")
        })
        .map_err(|error| format!("{}: {error}", path.display()))?;
        manifest
            .validate_new_release()
            .map_err(|error| format!("{}: {error}", path.display()))?;
        return Ok(manifest);
    }
    let manifest: PackageManifest = serde_json::from_slice(&bytes)
        .map_err(|error| format!("{} is invalid: {error}", path.display()))?;
    manifest
        .validate()
        .map_err(|error| format!("{}: {error}", path.display()))?;
    Ok(manifest)
}

fn collect_catalog_files(directory: &Path, files: &mut BTreeSet<PathBuf>) -> Result<(), String> {
    let mut entries = fs::read_dir(directory)
        .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?;
    entries.sort_by_key(std::fs::DirEntry::file_name);
    for entry in entries {
        let path = entry.path();
        let metadata = fs::symlink_metadata(&path)
            .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?;
        if metadata.file_type().is_symlink() {
            return Err(format!("{} must not be a symlink", path.display()));
        }
        if metadata.is_dir() {
            collect_catalog_files(&path, files)?;
        } else if metadata.is_file() {
            if path.extension().and_then(|extension| extension.to_str()) != Some("json") {
                return Err(format!(
                    "{} must be a JSON catalog manifest",
                    path.display()
                ));
            }
            files.insert(path);
        } else {
            return Err(format!("{} must be a regular file", path.display()));
        }
    }
    Ok(())
}

fn read_allowed_publishers(
    repository_root: &Path,
) -> Result<BTreeMap<String, Option<String>>, String> {
    let path = repository_root.join("policy/allowed-publishers.txt");
    let contents = fs::read_to_string(&path)
        .map_err(|error| format!("{} is unavailable: {error}", path.display()))?;
    let mut publishers = BTreeMap::<String, Option<String>>::new();
    for line in contents.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let (publisher, developer) = match line.split_once('=') {
            Some((publisher, name)) => {
                if !crate::model::valid_developer_name(name)
                    || publishers
                        .values()
                        .flatten()
                        .any(|reserved| reserved == name)
                {
                    return Err(format!("invalid or duplicate developer name '{name}'"));
                }
                (publisher, Some(name.to_owned()))
            }
            None => (line, None),
        };
        PackageId::new(format!("{publisher}/placeholder"))?;
        if publishers.insert(publisher.to_owned(), developer).is_some() {
            return Err(format!("publisher namespace '{publisher}' is duplicated"));
        }
    }
    if publishers.is_empty() {
        return Err("allowed publisher policy must not be empty".into());
    }
    Ok(publishers)
}

fn child_directories(parent: &Path, allow_readme: bool) -> Result<Vec<PathBuf>, String> {
    let mut directories = Vec::new();
    let entries = fs::read_dir(parent)
        .map_err(|error| format!("{} cannot be read: {error}", parent.display()))?;
    for entry in entries {
        let entry =
            entry.map_err(|error| format!("{} cannot be read: {error}", parent.display()))?;
        let metadata = fs::symlink_metadata(entry.path())
            .map_err(|error| format!("{} cannot be inspected: {error}", entry.path().display()))?;
        if allow_readme && metadata.is_file() && filename(&entry.path())? == "README.md" {
            continue;
        }
        if metadata.file_type().is_symlink() || !metadata.is_dir() {
            return Err(format!(
                "{} must contain directories only",
                parent.display()
            ));
        }
        directories.push(entry.path());
    }
    directories.sort();
    Ok(directories)
}

fn filename(path: &Path) -> Result<&str, String> {
    path.file_name()
        .and_then(|value| value.to_str())
        .ok_or_else(|| format!("{} has a non-portable name", path.display()))
}

#[cfg(test)]
#[path = "validate_tests.rs"]
mod tests;
