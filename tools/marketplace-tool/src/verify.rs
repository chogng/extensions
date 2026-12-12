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
use crate::homepage::catalog_data_bytes_from_repository;
use crate::language_index::LANGUAGE_INDEX_TARGET;
use crate::layout::REVOCATIONS_TARGET;
use crate::layout::RepositoryLayout;
use crate::metadata::package_catalog_metadata;
use crate::metadata::package_identity_metadata;
use crate::model::ExactPackageRef;
use crate::model::Submission;
use crate::package::verify_archive_bytes;
use crate::signing::runtime;
use crate::validate::validate_repository;

pub(crate) fn verify_distribution(
    repository_root: &Path,
    distribution_root: &Path,
    trusted_root: &Path,
) -> Result<(), String> {
    let source = validate_repository(repository_root)?;
    let submissions = &source.submissions;
    for &(name, contents) in STATIC_FILES {
        verify_site_file(distribution_root, name, contents.as_bytes())?;
    }
    let data = catalog_data_bytes_from_repository(submissions, repository_root, &source.listings)?;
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
        verify_target_set(&repository, submissions)?;
        verify_target(&repository, REVOCATIONS_TARGET, &source.revocations).await?;
        verify_target(&repository, LANGUAGE_INDEX_TARGET, &source.language_index).await?;
        for submission in submissions {
            verify_submission(&repository, submission, &source.listings).await?;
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
    submissions: &[Submission],
) -> Result<(), String> {
    let mut expected = BTreeSet::from([
        REVOCATIONS_TARGET.to_owned(),
        LANGUAGE_INDEX_TARGET.to_owned(),
    ]);
    for submission in submissions {
        let manifest = &submission.manifest;
        let package = RepositoryLayout::package_target(&manifest.id, &manifest.version)?;
        expected.insert(package.raw().to_owned());
        if manifest.icon.is_some() {
            expected.insert(RepositoryLayout::icon_target(
                &manifest.id,
                &manifest.version,
            ));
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
    listings: &crate::validate::PackageListings,
) -> Result<(), String> {
    let package = ExactPackageRef {
        id: submission.manifest.id.clone(),
        version: submission.manifest.version.clone(),
        digest: submission.snapshot.digest.clone(),
    };
    let target_name = RepositoryLayout::package_target(&package.id, &package.version)?;
    let role_name = format!("publishers/{}", package.id.publisher());
    let role = repository
        .delegated_role(&role_name)
        .ok_or_else(|| format!("publisher role '{role_name}' is missing"))?;
    let target = role
        .targets
        .as_ref()
        .and_then(|targets| targets.signed.targets.get(&target_name))
        .ok_or_else(|| format!("signed package target '{}' is missing", target_name.raw()))?;
    let expected_identity = package_identity_metadata(&package);
    let expected_catalog = package_catalog_metadata(&submission.manifest, &submission.snapshot);
    let listing = listings
        .get(&package.id)
        .map(|text| serde_json::json!(text));
    if target.custom.get("marketplaceListing") != listing.as_ref()
        || target.custom.get("marketplacePackage") != Some(&expected_identity)
        || target.custom.get("marketplaceCatalog") != Some(&expected_catalog)
    {
        return Err(format!(
            "signed catalog metadata for {}@{} does not match source",
            submission.manifest.id, submission.manifest.version
        ));
    }
    let bytes = read_target(repository, &target_name).await?;
    if let Some(icon) = &submission.manifest.icon {
        let name = TargetName::new(RepositoryLayout::icon_target(&package.id, &package.version))
            .map_err(|error| error.to_string())?;
        if !role
            .targets
            .as_ref()
            .is_some_and(|targets| targets.signed.targets.contains_key(&name))
            || read_target(repository, &name).await? != crate::package::archive_icon(&bytes, icon)?
        {
            return Err(format!("signed icon does not match package {}", package.id));
        }
    }
    if bytes.len() as u64 != target.length {
        return Err(format!(
            "signed package {}@{} has an inconsistent length",
            submission.manifest.id, submission.manifest.version
        ));
    }
    verify_archive_bytes(&bytes, &submission.snapshot).map_err(|error| {
        format!(
            "signed package {}@{} does not match the validated package snapshot: {error}",
            submission.manifest.id, submission.manifest.version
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
