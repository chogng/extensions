use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fs;
use std::path::Path;
use std::path::PathBuf;

use crate::layout::RepositoryLayout;
use crate::model::PackageId;
use crate::model::PackageManifest;
use crate::model::PackageSource;
use crate::model::PackageType;
use crate::model::PackageVersion;
use crate::model::Submission;
use crate::package::load_package;
use crate::revocation::validate_revocation_source;

const MAX_CATALOG_MANIFEST_BYTES: u64 = 1024 * 1024;

/// Editorial copy is shared across releases, outside immutable package manifests.
pub(crate) type PackageListings = BTreeMap<PackageId, PackageListing>;

#[derive(serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PackageListing {
    pub(crate) description: BTreeMap<String, String>,
    pub(crate) overview: BTreeMap<String, String>,
}

/// Discovery and signed targets use the same validated revocation snapshot.
pub(crate) struct ValidatedRepository {
    pub(crate) submissions: Vec<Submission>,
    pub(crate) listings: PackageListings,
    pub(crate) revocations: Vec<u8>,
    pub(crate) language_index: Vec<u8>,
}

pub(crate) fn validate_repository(repository_root: &Path) -> Result<ValidatedRepository, String> {
    let repository_root = repository_root
        .canonicalize()
        .map_err(|error| format!("repository root is unavailable: {error}"))?;
    let allowed_publishers = read_allowed_publishers(&repository_root)?;
    validate_template(
        &repository_root.join("templates/plugin"),
        PackageType::Plugin,
    )?;
    validate_template(&repository_root.join("templates/skill"), PackageType::Skill)?;
    validate_template(&repository_root.join("templates/mcp"), PackageType::Mcp)?;
    validate_template(
        &repository_root.join("templates/language"),
        PackageType::Language,
    )?;
    validate_template(&repository_root.join("templates/theme"), PackageType::Theme)?;
    validate_template(
        &repository_root.join("templates/editor"),
        PackageType::Editor,
    )?;
    validate_template(
        &repository_root.join("templates/localization"),
        PackageType::Localization,
    )?;

    let mut submissions = Vec::new();
    for package_type in PackageType::all() {
        let source_root = RepositoryLayout::source_root(&repository_root, package_type);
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
                let catalog_path = RepositoryLayout::catalog_path(
                    &repository_root,
                    package_type,
                    package_name,
                    &version,
                );
                let manifest = read_manifest(&catalog_path)?;
                if manifest.package_type != package_type {
                    return Err(format!(
                        "{} packageType '{}' does not match source root '{}'",
                        catalog_path.display(),
                        manifest.package_type,
                        package_type.family_directory()
                    ));
                }
                let manifest_package_name = manifest.id.name();
                if manifest_package_name != package_name || manifest.version != version {
                    return Err(format!(
                        "{} identity {}@{} does not match package directory {}@{}",
                        catalog_path.display(),
                        manifest.id,
                        manifest.version,
                        package_name,
                        version
                    ));
                }
                let publisher = manifest.id.publisher().to_owned();
                if !allowed_publishers.contains(&publisher) {
                    return Err(format!("publisher namespace '{publisher}' is not allowed"));
                }
                let snapshot = load_package(&version_root, &manifest)?;
                println!(
                    "validated {} {}@{} {} ({} files, {} bytes; {} consumer adapter(s))",
                    package_type,
                    manifest.id,
                    manifest.version,
                    snapshot.digest,
                    snapshot.stats.file_count,
                    snapshot.stats.total_bytes,
                    manifest.consumers.len()
                );
                submissions.push(Submission {
                    root: version_root,
                    revoked: false,
                    manifest,
                    snapshot,
                });
            }
        }
    }

    submissions.sort_by(|left, right| {
        (&left.manifest.id, &left.manifest.version)
            .cmp(&(&right.manifest.id, &right.manifest.version))
    });
    let mut package_versions = BTreeSet::new();
    for submission in &submissions {
        let identity = (&submission.manifest.id, &submission.manifest.version);
        if !package_versions.insert(identity) {
            return Err(format!(
                "package identity {}@{} is duplicated across package types",
                submission.manifest.id, submission.manifest.version
            ));
        }
    }
    reject_orphan_catalogs(&repository_root, &submissions)?;
    let revocations = validate_revocation_source(&repository_root, &mut submissions)?;
    let listings = read_listings(&repository_root, &submissions)?;
    let language_index = crate::language_index::language_index_bytes(&submissions)?;
    println!(
        "validated product-independent templates and {} published package submission(s)",
        submissions.len()
    );
    Ok(ValidatedRepository {
        submissions,
        listings,
        revocations,
        language_index,
    })
}

fn validate_template(template_root: &Path, expected_type: PackageType) -> Result<(), String> {
    let manifest = read_manifest(&template_root.join("catalog.json"))?;
    if manifest.package_type != expected_type {
        return Err(format!(
            "{} must declare packageType '{}'",
            template_root.display(),
            expected_type
        ));
    }
    load_package(&template_root.join("package"), &manifest)?;
    Ok(())
}

fn read_listings(root: &Path, submissions: &[Submission]) -> Result<PackageListings, String> {
    let listings: PackageListings = read_catalog_json(&root.join("distribution/listings.json"))?;
    let mut packages = BTreeSet::new();
    for submission in submissions {
        let manifest = &submission.manifest;
        packages.insert(&manifest.id);
        if !submission.revoked
            && manifest.package_type == PackageType::Plugin
            && manifest.source == PackageSource::Official
            && !listings
                .get(&manifest.id)
                .is_some_and(|listing| listing.description.contains_key("zh-CN"))
        {
            return Err(format!(
                "{} needs an official plugin listing in en and zh-CN",
                manifest.id
            ));
        }
    }
    for (id, listing) in &listings {
        if !packages.contains(id) {
            return Err(format!("listing references unknown package {id}"));
        }
        listing
            .validate()
            .map_err(|reason| format!("{id}: {reason}"))?;
    }
    Ok(listings)
}

impl PackageListing {
    fn validate(&self) -> Result<(), String> {
        if self.description.len() > 32
            || !self.description.contains_key("en")
            || !self.description.keys().eq(self.overview.keys())
        {
            return Err(
                "description and overview must have matching languages including en, at most 32"
                    .into(),
            );
        }
        for (locale, description) in &self.description {
            let overview = &self.overview[locale];
            if locale.is_empty()
                || locale.len() > 35
                || !locale
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || c == b'-')
            {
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
}

fn read_catalog_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, String> {
    let metadata = fs::symlink_metadata(path)
        .map_err(|error| format!("{} is required: {error}", path.display()))?;
    if metadata.file_type().is_symlink()
        || !metadata.is_file()
        || metadata.len() > MAX_CATALOG_MANIFEST_BYTES
    {
        return Err(format!(
            "{} must be a regular file under 1 MiB",
            path.display()
        ));
    }
    serde_json::from_slice(
        &fs::read(path).map_err(|error| format!("{} cannot be read: {error}", path.display()))?,
    )
    .map_err(|error| format!("{} is invalid: {error}", path.display()))
}

fn read_manifest(path: &Path) -> Result<PackageManifest, String> {
    let manifest: PackageManifest = read_catalog_json(path)?;
    manifest
        .validate()
        .map_err(|error| format!("{}: {error}", path.display()))?;
    Ok(manifest)
}

fn reject_orphan_catalogs(
    repository_root: &Path,
    submissions: &[Submission],
) -> Result<(), String> {
    let expected = submissions
        .iter()
        .map(|submission| {
            RepositoryLayout::catalog_relative(
                submission.manifest.package_type,
                submission.manifest.id.name(),
                &submission.manifest.version,
            )
        })
        .collect::<BTreeSet<_>>();
    let mut actual = BTreeSet::new();
    collect_catalog_files(
        repository_root,
        &repository_root.join("catalog"),
        &mut actual,
    )?;
    if actual != expected {
        return Err(format!(
            "catalog manifests must map one-to-one to package versions: expected {expected:?}, got {actual:?}"
        ));
    }
    Ok(())
}

fn collect_catalog_files(
    repository_root: &Path,
    directory: &Path,
    files: &mut BTreeSet<String>,
) -> Result<(), String> {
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
            collect_catalog_files(repository_root, &path, files)?;
        } else if metadata.is_file() {
            if path.extension().and_then(|extension| extension.to_str()) != Some("json") {
                return Err(format!(
                    "{} must be a JSON catalog manifest",
                    path.display()
                ));
            }
            let relative = path
                .strip_prefix(repository_root)
                .map_err(|_| "catalog path escaped repository root".to_owned())?
                .to_str()
                .ok_or_else(|| "catalog path is not portable UTF-8".to_owned())?
                .replace('\\', "/");
            files.insert(relative);
        } else {
            return Err(format!("{} must be a regular file", path.display()));
        }
    }
    Ok(())
}

pub(crate) fn read_allowed_publishers(repository_root: &Path) -> Result<BTreeSet<String>, String> {
    let path = repository_root.join("policy/allowed-publishers.txt");
    let contents = fs::read_to_string(&path)
        .map_err(|error| format!("{} is unavailable: {error}", path.display()))?;
    let mut publishers = BTreeSet::new();
    for line in contents.lines() {
        let publisher = line.trim();
        if publisher.is_empty() || publisher.starts_with('#') {
            continue;
        }
        PackageId::new(format!("{publisher}/placeholder"))?;
        if !publishers.insert(publisher.to_owned()) {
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
