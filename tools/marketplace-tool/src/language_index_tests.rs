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

    let index = String::from_utf8(language_index_bytes(&[second, first]).unwrap()).unwrap();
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
fn language_index_exposes_the_language_server_capability_reference() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "3.0.0",
        "displayName": "Rust Tools",
        "description": "Rust language support.",
        "license": "MIT",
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
        manifest,
        snapshot: snapshot(),
    }
}
