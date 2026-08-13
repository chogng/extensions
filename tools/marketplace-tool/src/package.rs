use std::fs;
use std::io::Write;
use std::path::Path;
use std::path::PathBuf;

use tough::TargetName;
use zeta_plugins::InstalledPluginRef;
use zeta_plugins::LocalPluginPackage;
use zeta_plugins::PackageFileStats;
use zeta_plugins::PluginManifest;
use zip::CompressionMethod;
use zip::DateTime;
use zip::ZipWriter;
use zip::write::SimpleFileOptions;

use crate::validate::Submission;

#[derive(Clone, Debug)]
pub(crate) struct PackageArtifact {
    pub(crate) package: InstalledPluginRef,
    pub(crate) manifest: PluginManifest,
    pub(crate) stats: PackageFileStats,
    pub(crate) path: PathBuf,
    pub(crate) target_name: TargetName,
}

pub(crate) fn write_package(
    submission: &Submission,
    targets_root: &Path,
) -> Result<PackageArtifact, String> {
    let package = LocalPluginPackage::load(&submission.root)
        .map_err(|error| format!("{}: {error}", submission.root.display()))?;
    let package_ref = InstalledPluginRef {
        id: package.manifest().id.clone(),
        version: package.manifest().version.clone(),
        digest: package.package_digest().clone(),
    };
    let target_name = TargetName::new(format!(
        "plugins/{}/{}.zip",
        submission.id.as_str(),
        submission.version
    ))
    .map_err(|error| error.to_string())?;
    let destination = targets_root.join(target_name.raw());
    let parent = destination
        .parent()
        .ok_or_else(|| "package target has no parent directory".to_owned())?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    write_deterministic_archive(&submission.root, &destination)?;

    Ok(PackageArtifact {
        package: package_ref,
        manifest: package.manifest().clone(),
        stats: package.stats(),
        path: destination,
        target_name,
    })
}

fn write_deterministic_archive(source: &Path, destination: &Path) -> Result<(), String> {
    let files = regular_files(source)?;
    let output = fs::File::create(destination)
        .map_err(|error| format!("{} cannot be created: {error}", destination.display()))?;
    let mut archive = ZipWriter::new(output);
    let options = SimpleFileOptions::default()
        .compression_method(CompressionMethod::Deflated)
        .compression_level(Some(9))
        .last_modified_time(DateTime::default())
        .unix_permissions(0o644);

    for path in files {
        let relative = path
            .strip_prefix(source)
            .map_err(|_| format!("{} is outside the package root", path.display()))?;
        let archive_name = relative
            .to_str()
            .ok_or_else(|| format!("{} has a non-portable path", path.display()))?
            .replace('\\', "/");
        archive
            .start_file(archive_name, options)
            .map_err(|error| format!("{} cannot be archived: {error}", path.display()))?;
        archive
            .write_all(
                &fs::read(&path)
                    .map_err(|error| format!("{} cannot be read: {error}", path.display()))?,
            )
            .map_err(|error| format!("{} cannot be archived: {error}", path.display()))?;
    }
    archive
        .finish()
        .map_err(|error| format!("{} cannot be finalized: {error}", destination.display()))?;
    Ok(())
}

fn regular_files(root: &Path) -> Result<Vec<PathBuf>, String> {
    let mut pending = vec![root.to_path_buf()];
    let mut files = Vec::new();
    while let Some(directory) = pending.pop() {
        let entries = fs::read_dir(&directory)
            .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?;
        for entry in entries {
            let entry = entry
                .map_err(|error| format!("{} cannot be read: {error}", directory.display()))?;
            let path = entry.path();
            let metadata = fs::symlink_metadata(&path)
                .map_err(|error| format!("{} cannot be inspected: {error}", path.display()))?;
            if metadata.file_type().is_symlink() {
                return Err(format!("{} must not be a symlink", path.display()));
            }
            if metadata.is_dir() {
                pending.push(path);
            } else if metadata.is_file() {
                files.push(path);
            } else {
                return Err(format!("{} must be a regular file", path.display()));
            }
        }
    }
    files.sort();
    Ok(files)
}

#[cfg(test)]
#[path = "package_tests.rs"]
mod tests;
