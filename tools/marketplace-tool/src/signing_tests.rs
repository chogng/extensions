use std::fs;
use zeta_plugins::LocalPluginPackage;

use super::*;

#[test]
fn http_delegation_alias_matches_the_tuf_encoded_metadata() {
    let root = tempfile::TempDir::new().unwrap();
    let metadata = root.path().join("metadata");
    fs::create_dir(&metadata).unwrap();
    let signed = br#"{"signed":"publisher"}"#;
    fs::write(metadata.join("publishers%2Fchogng.json"), signed).unwrap();

    write_http_delegation_aliases(&metadata, &["chogng".into()]).unwrap();

    assert_eq!(
        fs::read(metadata.join("publishers/chogng.json")).unwrap(),
        signed
    );
}

#[test]
fn signed_catalog_metadata_carries_discovery_without_changing_v1_identity() {
    let root = tempfile::TempDir::new().unwrap();
    let package_root = root.path().join("package");
    fs::create_dir_all(package_root.join(".zeta-plugin")).unwrap();
    fs::create_dir_all(package_root.join("skills/review")).unwrap();
    fs::write(package_root.join("skills/review/SKILL.md"), "# Review").unwrap();
    fs::write(
        package_root.join(".zeta-plugin/plugin.json"),
        r#"{
          "schemaVersion": 1,
          "id": "chogng/review",
          "version": "1.0.0",
          "displayName": "Review",
          "compatibility": {"zeta": ">=0.1.0"},
          "contributions": {"skills": [{"id": "review", "path": "skills/review"}]}
        }"#,
    )
    .unwrap();
    let package = LocalPluginPackage::load(&package_root).unwrap();
    let artifact = PackageArtifact {
        package: zeta_plugins::InstalledPluginRef {
            id: package.manifest().id.clone(),
            version: package.manifest().version.clone(),
            digest: package.package_digest().clone(),
        },
        manifest: package.manifest().clone(),
        stats: package.stats(),
        path: root.path().join("review.zip"),
        target_name: TargetName::new("plugins/chogng/review/1.0.0.zip").unwrap(),
    };

    let identity = plugin_identity_metadata(&artifact);
    let catalog = plugin_catalog_metadata(&artifact);

    assert_eq!(identity["schemaVersion"], 1);
    assert_eq!(identity["id"], "chogng/review");
    assert!(identity.get("manifest").is_none());
    assert_eq!(catalog["manifest"]["displayName"], "Review");
    assert_eq!(catalog["packageFileCount"], 2);
    assert!(catalog["packageSizeBytes"].as_u64().unwrap() > 0);
}
