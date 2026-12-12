use std::collections::BTreeMap;
use std::collections::HashMap;
use std::fs;
use std::num::NonZeroU64;
use std::path::Path;
use std::path::PathBuf;

use aws_lc_rs::rand::SystemRandom;
use aws_lc_rs::signature::Ed25519KeyPair;
use jiff::SignedDuration;
use jiff::Timestamp;
use tough::TargetName;
use tough::editor::RepositoryEditor;
use tough::editor::signed::SignedRole;
use tough::key_source::KeySource;
use tough::key_source::LocalKeySource;
use tough::schema::KeyHolder;
use tough::schema::PathPattern;
use tough::schema::PathSet;
use tough::schema::RoleKeys;
use tough::schema::RoleType;
use tough::schema::Root;
use tough::schema::Target;

use crate::language_index::LANGUAGE_INDEX_TARGET;
use crate::layout::REVOCATIONS_TARGET;
use crate::metadata::package_catalog_metadata;
use crate::metadata::package_identity_metadata;
use crate::package::PackageArtifact;

const ROOT_KEY: &str = "root.pk8";
const TARGETS_KEY: &str = "targets.pk8";
const SNAPSHOT_KEY: &str = "snapshot.pk8";
const TIMESTAMP_KEY: &str = "timestamp.pk8";
const PUBLISHER_KEY: &str = "publisher.pk8";
const KEY_FILES: [&str; 5] = [
    ROOT_KEY,
    TARGETS_KEY,
    SNAPSHOT_KEY,
    TIMESTAMP_KEY,
    PUBLISHER_KEY,
];

pub(crate) fn initialize_keys(key_root: &Path, trusted_root: &Path) -> Result<(), String> {
    if key_root.exists() || trusted_root.exists() {
        return Err("refusing to overwrite an existing key directory or trusted root".into());
    }
    fs::create_dir_all(key_root)
        .map_err(|error| format!("{} cannot be created: {error}", key_root.display()))?;
    restrict_directory(key_root)?;
    for filename in KEY_FILES {
        let key = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new())
            .map_err(|_| "Ed25519 key generation failed".to_owned())?;
        let path = key_root.join(filename);
        fs::write(&path, key.as_ref())
            .map_err(|error| format!("{} cannot be written: {error}", path.display()))?;
        restrict_file(&path)?;
    }

    let parent = trusted_root
        .parent()
        .ok_or_else(|| "trusted root output has no parent directory".to_owned())?;
    fs::create_dir_all(parent)
        .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    runtime()?.block_on(write_trusted_root(key_root, trusted_root))?;
    println!("initialized separate root, targets, snapshot, timestamp, and publisher keys");
    Ok(())
}

async fn write_trusted_root(key_root: &Path, destination: &Path) -> Result<(), String> {
    let root_source = key_source(key_root.join(ROOT_KEY));
    let targets_source = key_source(key_root.join(TARGETS_KEY));
    let snapshot_source = key_source(key_root.join(SNAPSHOT_KEY));
    let timestamp_source = key_source(key_root.join(TIMESTAMP_KEY));
    let role_sources = [
        (RoleType::Root, &root_source),
        (RoleType::Targets, &targets_source),
        (RoleType::Snapshot, &snapshot_source),
        (RoleType::Timestamp, &timestamp_source),
    ];
    let mut keys = HashMap::new();
    let mut roles = HashMap::new();
    for (role_type, sources) in role_sources {
        let signing_key = sources[0]
            .as_sign()
            .await
            .map_err(|error| format!("{role_type} key cannot be loaded: {error}"))?
            .tuf_key();
        let key_id = signing_key
            .key_id()
            .map_err(|error| format!("{role_type} key ID cannot be calculated: {error}"))?
            .clone();
        keys.insert(key_id.clone(), signing_key);
        roles.insert(
            role_type,
            RoleKeys {
                keyids: vec![key_id],
                threshold: NonZeroU64::new(1).expect("one is non-zero"),
                _extra: HashMap::new(),
            },
        );
    }
    let root = Root {
        spec_version: "1.0.0".into(),
        consistent_snapshot: false,
        version: NonZeroU64::new(1).expect("one is non-zero"),
        expires: expires_after_days(3650)?,
        keys,
        roles,
        _extra: HashMap::new(),
    };
    let signed = SignedRole::new(
        root.clone(),
        &KeyHolder::Root(root),
        &root_source,
        &SystemRandom::new(),
    )
    .await
    .map_err(|error| format!("trusted root cannot be signed: {error}"))?;
    fs::write(destination, signed.buffer())
        .map_err(|error| format!("{} cannot be written: {error}", destination.display()))?;
    Ok(())
}

pub(crate) async fn sign_distribution(
    key_root: &Path,
    trusted_root: &Path,
    distribution_root: &Path,
    version: NonZeroU64,
    artifacts: &[PackageArtifact],
    listings: &crate::validate::PackageListings,
) -> Result<(), String> {
    let targets_keys = key_source(key_root.join(TARGETS_KEY));
    let snapshot_keys = key_source(key_root.join(SNAPSHOT_KEY));
    let timestamp_keys = key_source(key_root.join(TIMESTAMP_KEY));
    let publisher_keys = key_source(key_root.join(PUBLISHER_KEY));
    let language_index_name = TargetName::new(LANGUAGE_INDEX_TARGET)
        .map_err(|error| format!("invalid language index target name: {error}"))?;
    let language_index_path = distribution_root
        .join("targets")
        .join(language_index_name.raw());
    let language_index_target = Target::from_path(&language_index_path)
        .await
        .map_err(|error| format!("language index target cannot be described: {error}"))?;
    let revocations_name = TargetName::new(REVOCATIONS_TARGET)
        .map_err(|error| format!("invalid revocations target name: {error}"))?;
    let revocations_path = distribution_root
        .join("targets")
        .join(revocations_name.raw());
    let revocations_target = Target::from_path(&revocations_path)
        .await
        .map_err(|error| format!("revocations target cannot be described: {error}"))?;

    let timestamp_expires = expires_after_days(14)?;
    let snapshot_expires = expires_after_days(30)?;
    let targets_expires = expires_after_days(90)?;
    let mut editor = RepositoryEditor::new(trusted_root)
        .await
        .map_err(|error| format!("trusted root cannot initialize TUF metadata: {error}"))?;
    editor
        .snapshot_version(version)
        .snapshot_expires(snapshot_expires)
        .timestamp_version(version)
        .timestamp_expires(timestamp_expires)
        .add_target(language_index_name, language_index_target)
        .map_err(|error| format!("language index target cannot be added: {error}"))?
        .add_target(revocations_name, revocations_target)
        .map_err(|error| format!("revocations target cannot be added: {error}"))?;

    let mut by_publisher = BTreeMap::<String, Vec<&PackageArtifact>>::new();
    for artifact in artifacts {
        let publisher = artifact.package.id.publisher();
        by_publisher
            .entry(publisher.to_owned())
            .or_default()
            .push(artifact);
    }
    let publishers = by_publisher.keys().cloned().collect::<Vec<_>>();
    for publisher in by_publisher.keys() {
        editor
            .delegate_role(
                &format!("publishers/{publisher}"),
                &publisher_keys,
                PathSet::Paths(vec![
                    PathPattern::new(format!("packages/{publisher}/*"))
                        .map_err(|error| format!("publisher target path is invalid: {error}"))?,
                ]),
                true,
                NonZeroU64::new(1).expect("one is non-zero"),
                targets_expires,
                version,
            )
            .await
            .map_err(|error| format!("publisher delegation cannot be created: {error}"))?;
    }
    editor
        .targets_version(version)
        .map_err(|error| format!("top-level targets version cannot be set: {error}"))?
        .targets_expires(targets_expires)
        .map_err(|error| format!("top-level targets expiration cannot be set: {error}"))?
        .sign_targets_editor(&targets_keys)
        .await
        .map_err(|error| format!("top-level targets cannot be signed: {error}"))?;

    for (publisher, publisher_artifacts) in by_publisher {
        editor
            .change_delegated_targets(&format!("publishers/{publisher}"))
            .map_err(|error| format!("publisher delegation cannot be selected: {error}"))?;
        for artifact in publisher_artifacts {
            if artifact.manifest.icon.is_some() {
                let path = crate::layout::RepositoryLayout::icon_target(
                    &artifact.package.id,
                    &artifact.package.version,
                );
                let icon = Target::from_path(distribution_root.join("targets").join(&path))
                    .await
                    .map_err(|error| format!("cannot describe {path}: {error}"))?;
                editor
                    .add_target(TargetName::new(path).map_err(|e| e.to_string())?, icon)
                    .map_err(|error| format!("cannot sign icon: {error}"))?;
            }
            let mut target = Target::from_path(&artifact.path).await.map_err(|error| {
                format!("{} cannot be described: {error}", artifact.path.display())
            })?;
            target.custom.insert(
                "marketplacePackage".into(),
                package_identity_metadata(&artifact.package),
            );
            target.custom.insert(
                "marketplaceCatalog".into(),
                package_catalog_metadata(&artifact.manifest, &artifact.snapshot),
            );
            if let Some(listing) = listings.get(&artifact.package.id) {
                target
                    .custom
                    .insert("marketplaceListing".into(), serde_json::json!(listing));
            }
            editor
                .add_target(artifact.target_name.clone(), target)
                .map_err(|error| {
                    format!("{} cannot be added: {error}", artifact.target_name.raw())
                })?;
        }
        editor
            .targets_version(version)
            .map_err(|error| format!("publisher targets version cannot be set: {error}"))?
            .targets_expires(targets_expires)
            .map_err(|error| format!("publisher targets expiration cannot be set: {error}"))?
            .sign_targets_editor(&publisher_keys)
            .await
            .map_err(|error| format!("publisher targets cannot be signed: {error}"))?;
    }

    let mut top_role_keys = Vec::<Box<dyn KeySource>>::new();
    top_role_keys.extend(targets_keys);
    top_role_keys.extend(snapshot_keys);
    top_role_keys.extend(timestamp_keys);
    let signed = editor
        .sign(&top_role_keys)
        .await
        .map_err(|error| format!("TUF repository cannot be signed: {error}"))?;
    let metadata_root = distribution_root.join("metadata");
    signed
        .write(&metadata_root)
        .await
        .map_err(|error| format!("TUF metadata cannot be written: {error}"))?;
    write_http_delegation_aliases(&metadata_root, &publishers)?;
    Ok(())
}

fn write_http_delegation_aliases(
    metadata_root: &Path,
    publishers: &[String],
) -> Result<(), String> {
    let aliases = metadata_root.join("publishers");
    fs::create_dir_all(&aliases)
        .map_err(|error| format!("{} cannot be created: {error}", aliases.display()))?;
    for publisher in publishers {
        let source = metadata_root.join(format!("publishers%2F{publisher}.json"));
        let destination = aliases.join(format!("{publisher}.json"));
        fs::copy(&source, &destination).map_err(|error| {
            format!(
                "delegated metadata alias {} cannot be written from {}: {error}",
                destination.display(),
                source.display()
            )
        })?;
    }
    Ok(())
}

pub(crate) fn require_signing_material(key_root: &Path, trusted_root: &Path) -> Result<(), String> {
    for filename in [TARGETS_KEY, SNAPSHOT_KEY, TIMESTAMP_KEY, PUBLISHER_KEY] {
        let path = key_root.join(filename);
        if !path.is_file() {
            return Err(format!("{} is required signing material", path.display()));
        }
    }
    if !trusted_root.is_file() {
        return Err(format!("{} is required", trusted_root.display()));
    }
    Ok(())
}

fn key_source(path: PathBuf) -> Vec<Box<dyn KeySource>> {
    vec![Box::new(LocalKeySource { path })]
}

fn expires_after_days(days: i64) -> Result<Timestamp, String> {
    Timestamp::now()
        .checked_add(SignedDuration::from_hours(days * 24))
        .map_err(|error| format!("metadata expiration cannot be calculated: {error}"))
}

pub(crate) fn runtime() -> Result<tokio::runtime::Runtime, String> {
    tokio::runtime::Builder::new_current_thread()
        .build()
        .map_err(|error| format!("async runtime cannot be created: {error}"))
}

#[cfg(unix)]
fn restrict_directory(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;

    fs::set_permissions(path, fs::Permissions::from_mode(0o700)).map_err(|error| {
        format!(
            "{} permissions cannot be restricted: {error}",
            path.display()
        )
    })
}

#[cfg(not(unix))]
fn restrict_directory(_path: &Path) -> Result<(), String> {
    Ok(())
}

#[cfg(unix)]
fn restrict_file(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;

    fs::set_permissions(path, fs::Permissions::from_mode(0o600)).map_err(|error| {
        format!(
            "{} permissions cannot be restricted: {error}",
            path.display()
        )
    })
}

#[cfg(not(unix))]
fn restrict_file(_path: &Path) -> Result<(), String> {
    Ok(())
}

#[cfg(test)]
#[path = "signing_tests.rs"]
mod tests;
