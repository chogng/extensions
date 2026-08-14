use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fs;
use std::io::Write;
use std::path::Path;

use crate::model::ExactPackageRef;
use crate::model::PackageId;
use crate::model::PackageVersion;
use crate::package::load_package;
use crate::validate::Submission;
use crate::validate::validate_repository;

const REVOCATIONS_PATH: &str = "revocations/revocations.json";

pub(crate) fn revoke_package(
    repository_root: &Path,
    id: &str,
    version: &str,
) -> Result<(), String> {
    let id = PackageId::new(id)?;
    let version = PackageVersion::new(version)?;
    let submissions = validate_repository(repository_root)?;
    let submission = submissions
        .iter()
        .find(|submission| submission.manifest.id == id && submission.manifest.version == version)
        .ok_or_else(|| format!("package {id}@{version} is not present in Marketplace source"))?;
    let snapshot = load_package(&submission.root, &submission.manifest)?;
    let package = ExactPackageRef {
        id,
        version,
        digest: snapshot.digest,
    };
    let path = repository_root.join(REVOCATIONS_PATH);
    let mut revoked = read_revocations(&path)?;
    if !revoked.insert(package.clone()) {
        println!(
            "revocation already contains {}@{} {}",
            package.id, package.version, package.digest
        );
        return Ok(());
    }
    write_revocations(&path, &revoked)?;
    println!(
        "revoked {}@{} {}",
        package.id, package.version, package.digest
    );
    Ok(())
}

pub(crate) fn validate_revocation_source(
    repository_root: &Path,
    submissions: &[Submission],
) -> Result<(), String> {
    let revoked = read_revocations(&repository_root.join(REVOCATIONS_PATH))?;
    let mut available = BTreeMap::new();
    for submission in submissions {
        let snapshot = load_package(&submission.root, &submission.manifest)?;
        available.insert(
            (
                submission.manifest.id.clone(),
                submission.manifest.version.clone(),
            ),
            snapshot.digest,
        );
    }
    for package in revoked {
        if let Some(digest) = available.get(&(package.id.clone(), package.version.clone()))
            && digest != &package.digest
        {
            return Err(format!(
                "revoked version {}@{} cannot be reused with different bytes",
                package.id, package.version
            ));
        }
    }
    Ok(())
}

pub(crate) fn read_revocations(path: &Path) -> Result<BTreeSet<ExactPackageRef>, String> {
    let bytes =
        fs::read(path).map_err(|error| format!("{} cannot be read: {error}", path.display()))?;
    parse_revocations(&bytes)
}

pub(crate) fn parse_revocations(bytes: &[u8]) -> Result<BTreeSet<ExactPackageRef>, String> {
    let value: serde_json::Value = serde_json::from_slice(bytes)
        .map_err(|error| format!("revocations JSON is invalid: {error}"))?;
    let object = value
        .as_object()
        .ok_or_else(|| "revocations document must be an object".to_owned())?;
    if object.len() != 2
        || object
            .get("schemaVersion")
            .and_then(serde_json::Value::as_u64)
            != Some(1)
    {
        return Err("revocations document must contain only schemaVersion 1 and revoked".into());
    }
    let entries = object
        .get("revoked")
        .and_then(serde_json::Value::as_array)
        .ok_or_else(|| "revocations document must contain a revoked array".to_owned())?;
    let mut exact_versions = BTreeMap::new();
    let mut revoked = BTreeSet::new();
    for value in entries {
        let entry = value
            .as_object()
            .ok_or_else(|| "each revocation must be an object".to_owned())?;
        if entry.len() != 3
            || !entry.contains_key("id")
            || !entry.contains_key("version")
            || !entry.contains_key("digest")
        {
            return Err("each revocation must contain only id, version, and digest".into());
        }
        let package: ExactPackageRef = serde_json::from_value(value.clone())
            .map_err(|error| format!("revocation package reference is invalid: {error}"))?;
        let key = (package.id.clone(), package.version.clone());
        if let Some(existing) = exact_versions.insert(key, package.digest.clone())
            && existing != package.digest
        {
            return Err("one package version cannot be revoked with multiple digests".into());
        }
        revoked.insert(package);
    }
    Ok(revoked)
}

fn write_revocations(path: &Path, revoked: &BTreeSet<ExactPackageRef>) -> Result<(), String> {
    let parent = path
        .parent()
        .ok_or_else(|| "revocations path has no parent directory".to_owned())?;
    let mut bytes = serde_json::to_vec_pretty(&serde_json::json!({
        "schemaVersion": 1,
        "revoked": revoked,
    }))
    .map_err(|error| format!("revocations cannot be serialized: {error}"))?;
    bytes.push(b'\n');
    let mut staging = tempfile::NamedTempFile::new_in(parent)
        .map_err(|error| format!("revocations staging file cannot be created: {error}"))?;
    staging
        .write_all(&bytes)
        .map_err(|error| format!("revocations staging file cannot be written: {error}"))?;
    staging
        .as_file()
        .sync_all()
        .map_err(|error| format!("revocations staging file cannot be synced: {error}"))?;
    staging
        .persist(path)
        .map_err(|error| format!("{} cannot be replaced: {}", path.display(), error.error))?;
    Ok(())
}

#[cfg(test)]
#[path = "revocation_tests.rs"]
mod tests;
