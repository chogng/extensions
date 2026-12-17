use std::collections::BTreeMap;
use std::fs;

use super::*;
use crate::metadata::package_metadata;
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

    write_http_delegation_aliases(&metadata, ["example"]).unwrap();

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
    let snapshot = crate::model::PackageSnapshot {
        mcp_previews: Default::default(),
        mcp_downloads: Vec::new(),
        digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
        stats: PackageFileStats {
            file_count: 4,
            total_bytes: 512,
        },
        consumer_metadata: BTreeMap::from([(
            "some-host".to_owned(),
            serde_json::json!({"arbitrary": true}),
        )]),
    };
    let fields = package_metadata(&manifest, &snapshot);
    let identity = &fields["marketplacePackage"];
    let catalog = &fields["marketplaceCatalog"];

    assert_eq!(identity["packageDigest"], snapshot.digest.to_string());
    assert_eq!(identity["schemaVersion"], 1);
    assert_eq!(identity["id"], "example/review");
    assert!(identity.get("manifest").is_none());
    assert_eq!(catalog["manifest"], serde_json::json!(manifest));
    assert!(!fields.contains_key("marketplaceListing"));
    assert_eq!(catalog["manifest"]["displayName"], "Review");
    assert_eq!(catalog["manifest"]["license"], "MIT");
    assert_eq!(
        catalog["manifest"]["uiTargets"],
        serde_json::json!(["ide", "agents"])
    );
    assert_eq!(catalog["consumerMetadata"]["some-host"]["arbitrary"], true);
    assert_eq!(catalog["packageFileCount"], 4);
    assert_eq!(catalog["packageSizeBytes"], 512);
}

#[test]
fn localized_manifest_generates_a_v1_summary_and_the_signed_translations() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../templates/plugin");
    let mut manifest = crate::validate::read_manifest(&root.join("package/plugin.json")).unwrap();
    manifest.show_download_count = Some(false);
    let snapshot = crate::package::load_package(&root.join("package"), &manifest).unwrap();
    let fields = package_metadata(&manifest, &snapshot);
    let catalog = &fields["marketplaceCatalog"];
    let listing = &fields["marketplaceListing"];
    assert_eq!(
        listing["description"],
        serde_json::json!(manifest.description)
    );
    assert_eq!(listing["overview"], serde_json::json!(manifest.overview));
    assert_eq!(
        catalog["manifest"]["description"],
        listing["description"]["en"]
    );
    assert_eq!(listing["developer"], "Example");
    assert_eq!(listing["updatedAt"], serde_json::json!(manifest.updated_at));
    for field in [
        "overview",
        "homepage",
        "showDownloadCount",
        "license",
        "developer",
        "updatedAt",
    ] {
        assert!(catalog["manifest"].get(field).is_none());
    }
    manifest.legacy_license = Some("LicenseRef-Ash".into());
    let legacy = package_metadata(&manifest, &snapshot);
    assert_eq!(
        legacy["marketplaceCatalog"]["manifest"]["license"],
        "LicenseRef-Ash"
    );
}
