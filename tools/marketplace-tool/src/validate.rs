use std::collections::BTreeSet;
use std::fs;
use std::path::Path;
use std::path::PathBuf;

use zeta_plugins::LocalPluginPackage;
use zeta_plugins::PluginId;
use zeta_plugins::PluginVersion;
use zeta_skills::SkillCatalog;
use zeta_skills::SkillName;
use zeta_skills::SkillSourceId;
use zeta_skills::SkillSourceRoot;

use crate::revocation::validate_revocation_source;

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct Submission {
    pub(crate) root: PathBuf,
    pub(crate) publisher: String,
    pub(crate) id: PluginId,
    pub(crate) version: PluginVersion,
}

pub(crate) fn validate_repository(repository_root: &Path) -> Result<Vec<Submission>, String> {
    let repository_root = repository_root
        .canonicalize()
        .map_err(|error| format!("repository root is unavailable: {error}"))?;
    let allowed_publishers = read_allowed_publishers(&repository_root)?;
    validate_plugin(&repository_root.join("templates/plugin"), None)?;

    let mut submissions = Vec::new();
    let plugins_root = repository_root.join("plugins");
    if plugins_root.exists() {
        for publisher_root in child_directories(&plugins_root)? {
            let publisher = filename(&publisher_root)?.to_owned();
            if !allowed_publishers.contains(&publisher) {
                return Err(format!("publisher namespace '{publisher}' is not allowed"));
            }
            for plugin_root in child_directories(&publisher_root)? {
                let plugin_name = filename(&plugin_root)?;
                for version_root in child_directories(&plugin_root)? {
                    let version = filename(&version_root)?;
                    let id = PluginId::new(format!("{publisher}/{plugin_name}"))
                        .map_err(|error| error.to_string())?;
                    let version = PluginVersion::new(version).map_err(|error| error.to_string())?;
                    validate_plugin(&version_root, Some((&id, &version)))?;
                    submissions.push(Submission {
                        root: version_root,
                        publisher: publisher.clone(),
                        id,
                        version,
                    });
                }
            }
        }
    }

    submissions.sort_by(|left, right| (&left.id, &left.version).cmp(&(&right.id, &right.version)));
    validate_revocation_source(&repository_root, &submissions)?;
    println!(
        "validated canonical template and {} immutable Plugin submission(s)",
        submissions.len()
    );
    Ok(submissions)
}

fn validate_plugin(
    plugin_root: &Path,
    expected: Option<(&PluginId, &PluginVersion)>,
) -> Result<(), String> {
    require_regular_file(plugin_root, "README.md")?;
    require_regular_file(plugin_root, "LICENSE")?;
    let package = LocalPluginPackage::load(plugin_root)
        .map_err(|error| format!("{}: {error}", plugin_root.display()))?;
    let manifest = package.manifest();

    if manifest.description.is_none() || manifest.license.is_none() {
        return Err(format!(
            "{}: Marketplace submissions require description and license metadata",
            plugin_root.display()
        ));
    }
    if let Some((expected_id, expected_version)) = expected
        && (&manifest.id != expected_id || &manifest.version != expected_version)
    {
        return Err(format!(
            "{}: manifest identity {}@{} does not match directory identity {}@{}",
            plugin_root.display(),
            manifest.id,
            manifest.version,
            expected_id,
            expected_version
        ));
    }

    validate_skills(plugin_root, &package)?;
    let stats = package.stats();
    println!(
        "validated {}@{} {} ({} files, {} bytes)",
        manifest.id,
        manifest.version,
        package.package_digest(),
        stats.file_count,
        stats.total_bytes
    );
    Ok(())
}

fn validate_skills(plugin_root: &Path, package: &LocalPluginPackage) -> Result<(), String> {
    for contribution in &package.manifest().contributions.skills {
        let source_id = SkillSourceId::new(format!(
            "plugin-{}:skill-source:{}",
            package.manifest().id,
            contribution.id
        ))
        .map_err(|error| error.to_string())?;
        let skill_name =
            SkillName::new(contribution.id.as_str()).map_err(|error| error.to_string())?;
        let source = SkillSourceRoot::plugin(
            source_id,
            skill_name,
            plugin_root.join(contribution.path.as_str()),
        )
        .map_err(|error| error.to_string())?;
        let catalog = SkillCatalog::discover(vec![source]).map_err(|error| error.to_string())?;
        let snapshot = catalog.snapshot();
        if let Some(diagnostic) = snapshot.diagnostics().first() {
            return Err(format!(
                "{}: Skill '{}' is invalid ({:?}): {}",
                plugin_root.display(),
                contribution.id,
                diagnostic.code(),
                diagnostic.message()
            ));
        }
        if snapshot.list().len() != 1 {
            return Err(format!(
                "{}: Skill '{}' was not discovered",
                plugin_root.display(),
                contribution.id
            ));
        }
    }
    Ok(())
}

fn read_allowed_publishers(repository_root: &Path) -> Result<BTreeSet<String>, String> {
    let path = repository_root.join("policy/allowed-publishers.txt");
    let contents = fs::read_to_string(&path)
        .map_err(|error| format!("{} is unavailable: {error}", path.display()))?;
    let mut publishers = BTreeSet::new();
    for line in contents.lines() {
        let publisher = line.trim();
        if publisher.is_empty() || publisher.starts_with('#') {
            continue;
        }
        PluginId::new(format!("{publisher}/placeholder"))
            .map_err(|error| format!("invalid publisher namespace '{publisher}': {error}"))?;
        if !publishers.insert(publisher.to_owned()) {
            return Err(format!("publisher namespace '{publisher}' is duplicated"));
        }
    }
    if publishers.is_empty() {
        return Err("allowed publisher policy must not be empty".into());
    }
    if publishers != BTreeSet::from(["chogng".to_owned()]) {
        return Err(
            "current signing configuration supports only the chogng publisher namespace".into(),
        );
    }
    Ok(publishers)
}

fn child_directories(parent: &Path) -> Result<Vec<PathBuf>, String> {
    let mut directories = Vec::new();
    let entries = fs::read_dir(parent)
        .map_err(|error| format!("{} cannot be read: {error}", parent.display()))?;
    for entry in entries {
        let entry =
            entry.map_err(|error| format!("{} cannot be read: {error}", parent.display()))?;
        let metadata = fs::symlink_metadata(entry.path())
            .map_err(|error| format!("{} cannot be inspected: {error}", entry.path().display()))?;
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

fn require_regular_file(root: &Path, relative: &str) -> Result<(), String> {
    let path = root.join(relative);
    let metadata = fs::symlink_metadata(&path)
        .map_err(|error| format!("{} is required: {error}", path.display()))?;
    if metadata.file_type().is_symlink() || !metadata.is_file() {
        return Err(format!("{} must be a regular file", path.display()));
    }
    Ok(())
}

fn filename(path: &Path) -> Result<&str, String> {
    path.file_name()
        .and_then(|value| value.to_str())
        .ok_or_else(|| format!("{} has a non-portable name", path.display()))
}

#[cfg(test)]
#[path = "validate_tests.rs"]
mod tests;
