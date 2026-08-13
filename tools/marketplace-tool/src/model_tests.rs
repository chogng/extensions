use serde_json::json;

use super::PackageManifest;

#[test]
fn product_independent_manifest_accepts_no_consumers() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "A generic review workflow.",
        "license": "MIT",
        "capabilities": [{
            "kind": "skill",
            "id": "review",
            "path": "skill"
        }]
    }))
    .unwrap();

    manifest.validate().unwrap();
    assert!(manifest.consumers.is_empty());
}

#[test]
fn consumer_metadata_is_optional_and_opaque() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "A generic review workflow.",
        "license": "MIT",
        "capabilities": [{
            "kind": "skill",
            "id": "review",
            "path": "skill"
        }],
        "consumers": {
            "some-host": {
                "compatibility": ">=2.0.0",
                "metadataPath": ".marketplace/consumers/some-host.json"
            }
        }
    }))
    .unwrap();

    manifest.validate().unwrap();
}

#[test]
fn language_metadata_is_explicit_and_bounded() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "1.0.0",
        "displayName": "Rust Tools",
        "description": "Language support for Rust.",
        "license": "MIT",
        "languages": [{
            "id": "rust",
            "displayName": "Rust",
            "aliases": ["rs"],
            "fileExtensions": [".rs"],
            "lsp": true
        }],
        "capabilities": [{
            "kind": "executable",
            "id": "rust-language-server",
            "path": "servers/rust-language-server"
        }]
    }))
    .unwrap();

    manifest.validate().unwrap();
    assert_eq!(manifest.languages[0].id, "rust");
    assert!(manifest.languages[0].lsp);
}

#[test]
fn plugin_rejects_asset_as_a_top_level_capability() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "plugin",
        "source": "thirdParty",
        "id": "community/example-plugin",
        "version": "1.0.0",
        "displayName": "Example Plugin",
        "description": "An invalid asset-only Plugin.",
        "license": "MIT",
        "capabilities": [{
            "kind": "asset",
            "id": "support-files",
            "path": "assets"
        }]
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();
    assert!(error.contains("asset"));
    assert!(error.contains("plugin"));
}

#[test]
fn plugin_rejects_a_skill_without_an_integration() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "plugin",
        "source": "thirdParty",
        "id": "community/example-plugin",
        "version": "1.0.0",
        "displayName": "Example Plugin",
        "description": "An invalid Skill-only Plugin.",
        "license": "MIT",
        "capabilities": [{
            "kind": "skill",
            "id": "example-workflow",
            "path": "skills/example-workflow"
        }]
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();
    assert!(error.contains("connector or mcp"));
}
