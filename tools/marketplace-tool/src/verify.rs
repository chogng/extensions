use std::collections::BTreeSet;
use std::fs;
use std::path::Path;

use tough::ExpirationEnforcement;
use tough::FilesystemTransport;
use tough::IntoVec;
use tough::RepositoryLoader;
use tough::TargetName;
use url::Url;

use crate::homepage::CATALOG_DATA_FILE;
use crate::homepage::STATIC_FILES;
use crate::homepage::catalog_data_bytes;
use crate::model::Submission;
use crate::package::verify_archive_bytes;
use crate::signing::runtime;
use crate::translations::localized_repository;
use crate::validate::ValidatedRepository;

pub(crate) fn verify_distribution(
    repository_root: &Path,
    distribution_root: &Path,
    trusted_root: &Path,
) -> Result<(), String> {
    let script = crate::homepage::catalog_script(repository_root)?;
    verify_site_file(distribution_root, crate::homepage::CATALOG_SCRIPT, &script)?;
    let source = localized_repository(repository_root)?;
    let submissions = &source.submissions;
    for (name, contents) in crate::docs::pages()? {
        verify_site_file(distribution_root, &name, contents.as_bytes())?;
    }
    for &(name, contents) in STATIC_FILES {
        verify_site_file(distribution_root, name, contents.as_bytes())?;
    }
    let data = catalog_data_bytes(submissions);
    verify_site_file(distribution_root, CATALOG_DATA_FILE, &data)?;
    let trusted_root =
        fs::read(trusted_root).map_err(|error| format!("trusted root cannot be read: {error}"))?;
    let metadata_url = directory_url(&distribution_root.join("metadata"))?;
    let targets_url = directory_url(&distribution_root.join("targets"))?;
    runtime()?.block_on(async {
        let repository = RepositoryLoader::new(&trusted_root, metadata_url, targets_url)
            .transport(FilesystemTransport)
            .expiration_enforcement(ExpirationEnforcement::Safe)
            .load()
            .await
            .map_err(|error| format!("signed distribution is invalid: {error}"))?;
        verify_target_set(&repository, &source)?;
        for (name, bytes) in &source.registry_targets {
            verify_target(&repository, name, bytes).await?;
        }
        for submission in submissions {
            verify_submission(&repository, submission).await?;
        }
        println!(
            "Marketplace independently accepted metadata version {} and {} package(s)",
            repository.targets().signed.version,
            submissions.len()
        );
        Ok(())
    })
}

fn verify_site_file(root: &Path, name: &str, expected: &[u8]) -> Result<(), String> {
    let path = root.join(name);
    let actual =
        fs::read(&path).map_err(|error| format!("{} cannot be read: {error}", path.display()))?;
    if actual != expected {
        return Err(format!(
            "{} does not match repository source",
            path.display()
        ));
    }
    Ok(())
}

fn verify_target_set(
    repository: &tough::Repository,
    source: &ValidatedRepository,
) -> Result<(), String> {
    let mut expected = BTreeSet::new();
    for (name, _) in &source.registry_targets {
        expected.insert((*name).to_owned());
    }
    for submission in &source.submissions {
        let manifest = &submission.manifest;
        expected.insert(manifest.package_target());
        if let Some((_, name)) = manifest.icon_target() {
            expected.insert(name);
        }
    }
    let actual = repository
        .all_targets()
        .map(|(name, _)| name.raw().to_owned())
        .collect::<BTreeSet<_>>();
    if actual != expected {
        return Err(format!(
            "signed target set does not match source: expected {expected:?}, got {actual:?}"
        ));
    }
    Ok(())
}

async fn verify_target(
    repository: &tough::Repository,
    name: &str,
    expected: &[u8],
) -> Result<(), String> {
    let name = TargetName::new(name).map_err(|error| format!("invalid target name: {error}"))?;
    if read_target(repository, &name).await? != expected {
        return Err(format!(
            "signed target '{}' does not match repository source",
            name.raw()
        ));
    }
    Ok(())
}

async fn verify_submission(
    repository: &tough::Repository,
    submission: &Submission,
) -> Result<(), String> {
    let manifest = &submission.manifest;
    let target_name =
        TargetName::new(manifest.package_target()).map_err(|error| error.to_string())?;
    let role_name = format!("publishers/{}", manifest.id.publisher());
    let role = repository
        .delegated_role(&role_name)
        .ok_or_else(|| format!("publisher role '{role_name}' is missing"))?;
    let target = role
        .targets
        .as_ref()
        .and_then(|targets| targets.signed.targets.get(&target_name))
        .ok_or_else(|| format!("signed package target '{}' is missing", target_name.raw()))?;
    if target.custom != submission.signed_metadata() {
        return Err(format!(
            "signed catalog metadata for {}@{} does not match source",
            manifest.id, manifest.version
        ));
    }
    let bytes = read_target(repository, &target_name).await?;
    if let Some((icon, path)) = manifest.icon_target() {
        let name = TargetName::new(path).map_err(|error| error.to_string())?;
        if !role
            .targets
            .as_ref()
            .is_some_and(|targets| targets.signed.targets.contains_key(&name))
            || read_target(repository, &name).await? != crate::package::archive_icon(&bytes, icon)?
        {
            return Err(format!(
                "signed icon does not match package {}",
                manifest.id
            ));
        }
    }
    if bytes.len() as u64 != target.length {
        return Err(format!(
            "signed package {}@{} has an inconsistent length",
            manifest.id, manifest.version
        ));
    }
    verify_archive_bytes(&bytes, &submission.snapshot).map_err(|error| {
        format!(
            "signed package {}@{} does not match the validated package snapshot: {error}",
            manifest.id, manifest.version
        )
    })?;
    Ok(())
}

async fn read_target(repository: &tough::Repository, name: &TargetName) -> Result<Vec<u8>, String> {
    repository
        .read_target(name)
        .await
        .map_err(|error| format!("target '{}' cannot be read: {error}", name.raw()))?
        .ok_or_else(|| format!("target '{}' is missing", name.raw()))?
        .into_vec()
        .await
        .map_err(|error| format!("target '{}' failed digest validation: {error}", name.raw()))
}

fn directory_url(path: &Path) -> Result<Url, String> {
    let absolute = path.canonicalize().map_err(|error| {
        format!(
            "{} cannot be resolved for a file URL: {error}",
            path.display()
        )
    })?;
    Url::from_directory_path(&absolute)
        .map_err(|_| format!("{} cannot be represented as a file URL", absolute.display()))
}

#[cfg(test)]
mod tests {
    use super::directory_url;

    #[test]
    fn directory_url_accepts_relative_paths() {
        let url = directory_url(std::path::Path::new(".")).unwrap();

        assert_eq!(url.scheme(), "file");
        assert!(url.path().ends_with('/'));
    }
}
