use std::path::PathBuf;

use serde_json::json;

use super::language_index_bytes;
use crate::model::PackageDigest;
use crate::model::PackageFileStats;
use crate::model::PackageManifest;
use crate::model::PackageSnapshot;
use crate::model::Submission;

fn snapshot() -> PackageSnapshot {
    PackageSnapshot {
        mcp_previews: Default::default(),
        mcp_downloads: Vec::new(),
        digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
        stats: PackageFileStats {
            file_count: 0,
            total_bytes: 0,
        },
        consumer_metadata: std::collections::BTreeMap::new(),
    }
}

#[test]
fn language_index_groups_packages_by_language() {
    let first = submission(
        "community/rust-tools",
        "1.0.0",
        json!([{
            "id": "rust",
            "displayName": "Rust",
            "aliases": ["rs"],
            "fileExtensions": [".rs"],
            "lsp": true
        }]),
    );
    let second = submission(
        "community/rust-tools",
        "2.0.0",
        json!([{
            "id": "rust",
            "displayName": "Rust",
            "aliases": ["rust-lang"],
            "fileExtensions": [".rs", ".ron"]
        }]),
    );

    let mut unlisted = submission(
        "legacy/rust-tools",
        "1.0.0",
        json!([{"id":"rust","displayName":"Rust","fileExtensions":[".legacy"]}]),
    );
    unlisted.unlisted = true;
    let index =
        String::from_utf8(language_index_bytes(&[second, first, unlisted]).unwrap()).unwrap();
    let value: serde_json::Value = serde_json::from_str(&index).unwrap();

    assert_eq!(value["schemaVersion"], 2);
    assert_eq!(value["languages"][0]["id"], "rust");
    assert_eq!(value["languages"][0]["displayName"], "Rust");
    assert_eq!(
        value["languages"][0]["packages"].as_array().unwrap().len(),
        2
    );
    assert_eq!(value["languages"][0]["packages"][0]["version"], "1.0.0");
    assert_eq!(value["languages"][0]["packages"][0]["lsp"], true);
    assert!(
        value["languages"][0]["packages"][0]
            .get("languageServer")
            .is_none()
    );
    assert_eq!(
        value["languages"][0]["fileExtensions"].as_array().unwrap(),
        &[json!(".ron"), json!(".rs")]
    );
}

#[test]
fn revoked_versions_do_not_contribute_language_metadata() {
    let mut releases = [
        submission(
            "community/tools",
            "1.0.0",
            json!([{"id":"rust", "displayName":"Rust"}]),
        ),
        submission(
            "community/tools",
            "2.0.0",
            json!([
                {"id":"rust", "displayName":"Rust", "aliases":["revoked-alias"]},
                {"id":"extra", "displayName":"Extra"}
            ]),
        ),
    ];
    let root = tempfile::TempDir::new().unwrap();
    let path = root.path().join(crate::layout::REVOCATIONS_SOURCE);
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    let bytes = json!({"schemaVersion":1, "revoked":[{
        "id":"community/tools", "version":"2.0.0", "digest":releases[1].snapshot.digest
    }]})
    .to_string();
    std::fs::write(&path, &bytes).unwrap();
    let validated =
        crate::revocation::validate_revocation_source(root.path(), &mut releases).unwrap();
    assert_eq!(validated, bytes.as_bytes());
    let index: serde_json::Value =
        serde_json::from_slice(&language_index_bytes(&releases).unwrap()).unwrap();
    assert_eq!(
        index["languages"],
        json!([{
            "id":"rust", "displayName":"Rust", "packages":[{"id":"community/tools", "version":"1.0.0"}]
        }])
    );

    releases[1].snapshot.digest = PackageDigest::new(format!("sha256:{}", "b".repeat(64))).unwrap();
    assert!(crate::revocation::validate_revocation_source(root.path(), &mut releases).is_err());
}

#[test]
fn language_index_exposes_the_language_server_capability_reference() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "3.0.0",
        "displayName": "Rust Tools",
        "description": "Rust language support.",
        "languages": [{
            "id": "rust",
            "displayName": "Rust",
            "fileExtensions": [".rs"],
            "languageServer": "rust-language-server"
        }],
        "capabilities": [
            {
                "kind": "asset",
                "id": "language-assets",
                "path": "language"
            },
            {
                "kind": "executable",
                "id": "rust-language-server",
                "path": "server/rust-language-server",
                "runtime": "node"
            }
        ]
    }))
    .unwrap();
    manifest.validate().unwrap();
    let submission = Submission {
        root: PathBuf::from("package"),
        revoked: false,
        unlisted: false,
        recommendation_rank: None,
        manifest,
        snapshot: snapshot(),
    };

    let index = String::from_utf8(language_index_bytes(&[submission]).unwrap()).unwrap();
    let value: serde_json::Value = serde_json::from_str(&index).unwrap();
    let package = &value["languages"][0]["packages"][0];

    assert_eq!(package["lsp"], true);
    assert_eq!(package["languageServer"], "rust-language-server");
}

fn submission(id: &str, version: &str, languages: serde_json::Value) -> Submission {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "language",
        "source": "thirdParty",
        "id": id,
        "version": version,
        "displayName": "Language package",
        "description": "A language package.",
        "license": "MIT",
        "languages": languages,
        "capabilities": [{
            "kind": "asset",
            "id": "language-assets",
            "path": "language"
        }]
    }))
    .unwrap();
    Submission {
        root: PathBuf::from("package"),
        revoked: false,
        unlisted: false,
        recommendation_rank: None,
        manifest,
        snapshot: snapshot(),
    }
}
