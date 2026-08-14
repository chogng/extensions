use std::fs;
use std::num::NonZeroU64;
use std::path::Path;

use crate::homepage::write_homepage;
use crate::language_index::write_language_index;
use crate::layout::REVOCATIONS_SOURCE;
use crate::layout::REVOCATIONS_TARGET;
use crate::package::PackageArtifact;
use crate::package::write_package;
use crate::signing::require_signing_material;
use crate::signing::runtime;
use crate::signing::sign_distribution;
use crate::validate::validate_repository;

pub(crate) fn build_distribution(
    repository_root: &Path,
    key_root: &Path,
    trusted_root: &Path,
    output_root: &Path,
    metadata_version: u64,
) -> Result<(), String> {
    let version = NonZeroU64::new(metadata_version)
        .ok_or_else(|| "metadata version must be greater than zero".to_owned())?;
    let submissions = validate_repository(repository_root)?;
    if submissions.is_empty() {
        return Err("the distribution must contain at least one package".into());
    }
    require_signing_material(key_root, trusted_root)?;
    let parent = output_parent(output_root)?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    ensure_safe_output(repository_root, key_root, output_root)?;
    let staging = tempfile::Builder::new()
        .prefix(".marketplace-dist-")
        .tempdir_in(parent)
        .map_err(|error| format!("distribution staging directory cannot be created: {error}"))?;
    let targets_root = staging.path().join("targets");
    let mut artifacts = Vec::<PackageArtifact>::new();
    for submission in &submissions {
        artifacts.push(write_package(submission, &targets_root)?);
    }
    write_language_index(&submissions, &targets_root)?;
    write_revocations(repository_root, &targets_root)?;
    runtime()?.block_on(sign_distribution(
        key_root,
        trusted_root,
        staging.path(),
        version,
        &artifacts,
    ))?;
    write_homepage(&submissions, repository_root, staging.path())?;

    if output_root.exists() {
        fs::remove_dir_all(output_root)
            .map_err(|error| format!("{} cannot be replaced: {error}", output_root.display()))?;
    }
    fs::rename(staging.keep(), output_root).map_err(|error| {
        format!(
            "{} cannot be published locally: {error}",
            output_root.display()
        )
    })?;
    println!(
        "built metadata version {metadata_version} with {} signed package target(s)",
        artifacts.len()
    );
    Ok(())
}

fn ensure_safe_output(
    repository_root: &Path,
    key_root: &Path,
    output_root: &Path,
) -> Result<(), String> {
    let filename = output_root
        .file_name()
        .ok_or_else(|| "distribution output must be a named directory".to_owned())?;
    if filename.is_empty() {
        return Err("distribution output must be a named directory".into());
    }
    let parent = output_parent(output_root)?
        .canonicalize()
        .map_err(|error| format!("distribution output parent is unavailable: {error}"))?;
    let resolved = parent.join(filename);
    for protected in [repository_root, key_root] {
        let protected = protected
            .canonicalize()
            .map_err(|error| format!("{} is unavailable: {error}", protected.display()))?;
        if resolved == protected {
            return Err(format!(
                "refusing to replace protected directory {}",
                protected.display()
            ));
        }
    }
    if output_root.exists() {
        let metadata = fs::symlink_metadata(output_root)
            .map_err(|error| format!("{} cannot be inspected: {error}", output_root.display()))?;
        if metadata.file_type().is_symlink() || !metadata.is_dir() {
            return Err("distribution output must be a real directory when it exists".into());
        }
    }
    Ok(())
}

fn output_parent(output_root: &Path) -> Result<&Path, String> {
    let parent = output_root
        .parent()
        .ok_or_else(|| "distribution output has no parent directory".to_owned())?;
    if parent.as_os_str().is_empty() {
        Ok(Path::new("."))
    } else {
        Ok(parent)
    }
}

fn write_revocations(repository_root: &Path, targets_root: &Path) -> Result<(), String> {
    let source = repository_root.join(REVOCATIONS_SOURCE);
    let bytes = fs::read(&source)
        .map_err(|error| format!("{} cannot be read: {error}", source.display()))?;
    crate::revocation::parse_revocations(&bytes)?;
    let destination = targets_root.join(REVOCATIONS_TARGET);
    let parent = destination
        .parent()
        .ok_or_else(|| "revocations target has no parent directory".to_owned())?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    fs::write(&destination, bytes)
        .map_err(|error| format!("{} cannot be written: {error}", destination.display()))?;
    Ok(())
}
