use std::fs;
use std::num::NonZeroU64;
use std::path::Path;
use std::path::PathBuf;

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
    ensure_safe_output(repository_root, key_root, output_root)?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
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

    publish_staging(staging.keep(), output_root, parent)?;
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
    let resolved = if output_root.exists() {
        output_root
            .canonicalize()
            .map_err(|error| format!("{} cannot be resolved: {error}", output_root.display()))?
    } else {
        resolve_output_path(output_root)?
    };
    for protected in [repository_root, key_root] {
        let protected = protected
            .canonicalize()
            .map_err(|error| format!("{} is unavailable: {error}", protected.display()))?;
        if resolved == protected
            || resolved.starts_with(&protected)
            || protected.starts_with(&resolved)
        {
            return Err(format!(
                "refusing to replace a path that overlaps protected directory {}",
                protected.display()
            ));
        }
    }
    if let Ok(metadata) = fs::symlink_metadata(output_root) {
        if metadata.file_type().is_symlink() || !metadata.is_dir() {
            return Err("distribution output must be a real directory when it exists".into());
        }
    } else if output_root.exists() {
        return Err(format!("{} cannot be inspected", output_root.display()));
    }
    Ok(())
}

fn resolve_output_path(output_root: &Path) -> Result<PathBuf, String> {
    let filename = output_root
        .file_name()
        .ok_or_else(|| "distribution output must be a named directory".to_owned())?;
    let mut missing = Vec::new();
    let mut existing = output_parent(output_root)?;
    while !existing.exists() {
        let component = existing
            .file_name()
            .ok_or_else(|| "distribution output parent is unavailable".to_owned())?;
        missing.push(component.to_owned());
        existing = existing
            .parent()
            .ok_or_else(|| "distribution output parent is unavailable".to_owned())?;
    }
    let mut resolved = existing
        .canonicalize()
        .map_err(|error| format!("distribution output parent is unavailable: {error}"))?;
    for component in missing.iter().rev() {
        resolved.push(component);
    }
    resolved.push(filename);
    Ok(resolved)
}

fn publish_staging(staging: PathBuf, output_root: &Path, parent: &Path) -> Result<(), String> {
    let existing_output = match fs::symlink_metadata(output_root) {
        Ok(metadata) => {
            if metadata.file_type().is_symlink() || !metadata.is_dir() {
                return Err("distribution output must be a real directory when it exists".into());
            }
            true
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => false,
        Err(error) => {
            return Err(format!(
                "{} cannot be inspected: {error}",
                output_root.display()
            ));
        }
    };
    let backup = if existing_output {
        let placeholder = tempfile::Builder::new()
            .prefix(".marketplace-old-")
            .tempdir_in(parent)
            .map_err(|error| format!("distribution backup directory cannot be created: {error}"))?;
        let backup = placeholder.keep();
        fs::remove_dir(&backup)
            .map_err(|error| format!("distribution backup path cannot be prepared: {error}"))?;
        fs::rename(output_root, &backup).map_err(|error| {
            format!(
                "{} cannot be moved aside for atomic replacement: {error}",
                output_root.display()
            )
        })?;
        Some(backup)
    } else {
        None
    };

    if let Err(error) = fs::rename(&staging, output_root) {
        let restore_error = backup.as_ref().and_then(|backup| {
            fs::rename(backup, output_root)
                .err()
                .map(|restore| restore.to_string())
        });
        let _ = fs::remove_dir_all(&staging);
        return Err(match restore_error {
            Some(restore) => format!(
                "{} cannot be published locally: {error}; original output could not be restored: {restore}",
                output_root.display()
            ),
            None => format!(
                "{} cannot be published locally: {error}",
                output_root.display()
            ),
        });
    }

    if let Some(backup) = backup {
        fs::remove_dir_all(&backup).map_err(|error| {
            format!(
                "{} was published, but the previous output could not be cleaned up: {error}",
                output_root.display()
            )
        })?;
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

#[cfg(test)]
mod tests {
    use super::ensure_safe_output;

    #[test]
    fn output_inside_repository_is_rejected() {
        let root = tempfile::TempDir::new().unwrap();
        let repository = root.path().join("repository");
        let keys = root.path().join("keys");
        std::fs::create_dir_all(&repository).unwrap();
        std::fs::create_dir_all(&keys).unwrap();

        let error =
            ensure_safe_output(&repository, &keys, &repository.join("distribution")).unwrap_err();

        assert!(error.contains("protected directory"));
    }

    #[test]
    fn output_ancestor_of_repository_is_rejected() {
        let root = tempfile::TempDir::new().unwrap();
        let output = root.path().join("output");
        let repository = output.join("repository");
        let keys = root.path().join("keys");
        std::fs::create_dir_all(&repository).unwrap();
        std::fs::create_dir_all(&keys).unwrap();

        let error = ensure_safe_output(&repository, &keys, &output).unwrap_err();

        assert!(error.contains("protected directory"));
    }
}
