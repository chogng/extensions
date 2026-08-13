use std::path::PathBuf;

use serde_json::json;

use super::language_index_bytes;
use crate::model::PackageManifest;
use crate::validate::Submission;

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

    assert_eq!(value["schemaVersion"], 1);
    assert_eq!(value["languages"][0]["id"], "rust");
    assert_eq!(value["languages"][0]["displayName"], "Rust");
    assert_eq!(
        value["languages"][0]["packages"].as_array().unwrap().len(),
        2
    );
    assert_eq!(value["languages"][0]["packages"][0]["version"], "1.0.0");
    assert_eq!(value["languages"][0]["packages"][0]["lsp"], true);
    assert_eq!(
        value["languages"][0]["fileExtensions"].as_array().unwrap(),
        &[json!(".ron"), json!(".rs")]
    );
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
    }
}
