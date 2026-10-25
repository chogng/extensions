use std::collections::BTreeMap;
use std::fs;

use tough::TargetName;

use super::*;
use crate::metadata::package_catalog_metadata;
use crate::metadata::package_identity_metadata;
use crate::model::ExactPackageRef;
use crate::model::PackageDigest;
use crate::model::PackageFileStats;
use crate::model::PackageManifest;

#[test]
fn http_delegation_alias_matches_the_tuf_encoded_metadata() {
    let root = tempfile::TempDir::new().unwrap();
    let metadata = root.path().join("metadata");
    fs::create_dir(&metadata).unwrap();
    let signed = br#"{"signed":"publisher"}"#;
    fs::write(metadata.join("publishers%2Fexample.json"), signed).unwrap();

    write_http_delegation_aliases(&metadata, &["example".into()]).unwrap();

    assert_eq!(
        fs::read(metadata.join("publishers/example.json")).unwrap(),
        signed
    );
}

#[test]
fn signed_metadata_carries_generic_catalog_and_opaque_consumers() {
    let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
        "schemaVersion": 1,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "example/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "license": "MIT",
        "uiTargets": ["ide", "agents"],
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}],
        "consumers": {"some-host": {"metadataPath": ".marketplace/consumers/some-host.json"}}
    }))
    .unwrap();
    let package = ExactPackageRef {
        id: manifest.id.clone(),
        version: manifest.version.clone(),
        digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
    };
    let artifact = PackageArtifact {
        package,
        manifest,
        snapshot: crate::model::PackageSnapshot {
            digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
            stats: PackageFileStats {
                file_count: 4,
                total_bytes: 512,
            },
            consumer_metadata: BTreeMap::from([(
                "some-host".to_owned(),
                serde_json::json!({"arbitrary": true}),
            )]),
        },
        path: std::path::PathBuf::from("review.zip"),
        target_name: TargetName::new("packages/example/review/1.0.0.zip").unwrap(),
    };

    let identity = package_identity_metadata(&artifact.package);
    let catalog = package_catalog_metadata(&artifact.manifest, &artifact.snapshot);

    assert_eq!(identity["schemaVersion"], 1);
    assert_eq!(identity["id"], "example/review");
    assert!(identity.get("manifest").is_none());
    assert_eq!(catalog["manifest"]["displayName"], "Review");
    assert_eq!(
        catalog["manifest"]["uiTargets"],
        serde_json::json!(["ide", "agents"])
    );
    assert_eq!(catalog["consumerMetadata"]["some-host"]["arbitrary"], true);
    assert_eq!(catalog["packageFileCount"], 4);
    assert_eq!(catalog["packageSizeBytes"], 512);
}
