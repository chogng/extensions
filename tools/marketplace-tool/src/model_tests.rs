use serde_json::json;

use super::PackageManifest;

#[test]
fn legacy_license_is_preserved_only_as_a_valid_string() {
    let mut value: serde_json::Value = serde_json::to_value(
        crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/skill/package/plugin.json"),
        )
        .unwrap(),
    )
    .unwrap();
    for invalid in [json!(null), json!(42), json!(" "), json!("a".repeat(4097))] {
        value["license"] = invalid;
        if let Ok(manifest) = serde_json::from_value::<PackageManifest>(value.clone()) {
            assert!(manifest.validate().is_err());
        }
    }
    value["license"] = json!("Apache-2.0");
    let manifest: PackageManifest = serde_json::from_value(value.clone()).unwrap();
    manifest.validate().unwrap();
    assert_eq!(serde_json::to_value(manifest).unwrap(), value);
}

#[test]
fn localized_copy_and_display_options_round_trip_and_are_validated_together() {
    let mut value = json!({
        "schemaVersion": 2, "packageType": "skill", "source": "thirdParty",
        "id": "example/review", "version": "1.0.0", "displayName": "Review",
        "description": {"en": "Review changes.", "zh-CN": "审查改动。"},
        "overview": {"en": "Ask about a diff.", "zh-CN": "询问改动详情。"},
        "homepage": "https://example.com/review", "showDownloadCount": false,
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    });
    let manifest: PackageManifest = serde_json::from_value(value.clone()).unwrap();
    manifest.validate().unwrap();
    assert_eq!(serde_json::to_value(manifest).unwrap(), value);
    for (pointer, replacement) in [
        ("/schemaVersion", json!(1)),
        (
            "/description",
            json!("Plain text with a localized overview."),
        ),
        ("/overview", json!(null)),
        ("/overview", json!({"en": "Missing translation."})),
        ("/overview/en", json!(" Review changes. ")),
        ("/overview/en", json!(" ")),
        ("/overview/zh-CN", json!("字".repeat(1366))),
        ("/description/en", json!("Read\nfiles.")),
        ("/description/zh-CN", json!("字".repeat(121))),
        ("/homepage", json!("http://example.com")),
        ("/homepage", json!("https://user@example.com")),
        ("/homepage", json!("https://example.com/#details")),
    ] {
        let mut invalid = value.clone();
        *invalid.pointer_mut(pointer).unwrap() = replacement;
        let invalid: PackageManifest = serde_json::from_value(invalid).unwrap();
        assert!(invalid.validate().is_err(), "{pointer}");
    }
    for key in ["description", "overview"] {
        value[key].as_object_mut().unwrap().remove("en");
    }
    let missing_english: PackageManifest = serde_json::from_value(value).unwrap();
    assert!(missing_english.validate().is_err());
}

#[test]
fn schema_two_editor_family_requires_one_editor_asset_and_explicit_executable_runtimes() {
    let value = json!({
        "schemaVersion": 2, "packageType": "editor", "source": "thirdParty",
        "id": "example/editor", "version": "1.0.0", "displayName": "Example Editor",
        "description": "An editor extension.",
        "capabilities": [
            { "kind": "asset", "id": "editor-resources", "path": "editor" },
            { "kind": "executable", "id": "native-runtime", "path": "bin/editor", "runtime": "direct" }
        ]
    });
    let manifest: PackageManifest = serde_json::from_value(value.clone()).unwrap();
    manifest.validate().unwrap();
    assert_eq!(manifest.package_type.family_directory(), "editors");
    for (pointer, replacement) in [
        ("/schemaVersion", json!(1)),
        ("/capabilities/0/path", json!("assets")),
        ("/capabilities/0/kind", json!("connector")),
        ("/capabilities/1/runtime", serde_json::Value::Null),
    ] {
        let mut invalid = value.clone();
        *invalid.pointer_mut(pointer).unwrap() = replacement;
        let invalid: PackageManifest = serde_json::from_value(invalid).unwrap();
        assert!(invalid.validate().is_err(), "{pointer}");
    }
}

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
    assert!(manifest.ui_targets.is_none());
    assert!(
        serde_json::to_value(&manifest)
            .unwrap()
            .get("uiTargets")
            .is_none()
    );
}

#[test]
fn ui_targets_validate_author_declarations_without_inferring_from_package_type() {
    let base = json!({
        "schemaVersion": 2, "packageType": "skill", "source": "official",
        "id": "example/review", "version": "1.0.0", "displayName": "Review",
        "description": "Review changes.",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    });
    for targets in [
        json!(["ide"]),
        json!(["agents"]),
        json!(["ide", "agents"]),
        json!(["agents", "ide"]),
    ] {
        let mut value = base.clone();
        value["uiTargets"] = targets.clone();
        let manifest: PackageManifest = serde_json::from_value(value).unwrap();
        manifest.validate().unwrap();
        assert_eq!(
            serde_json::to_value(manifest).unwrap()["uiTargets"],
            targets
        );
    }
    for targets in [
        json!([]),
        json!(["ide", "ide"]),
        json!(["agents", "agents"]),
        json!(["ide", "agents", "ide"]),
        json!(["web"]),
        json!("ide"),
    ] {
        let mut value = base.clone();
        value["uiTargets"] = targets;
        if let Ok(manifest) = serde_json::from_value::<PackageManifest>(value) {
            assert!(manifest.validate().is_err());
        }
    }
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
fn schema_two_rejects_consumer_metadata() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "plugin",
        "source": "thirdParty",
        "id": "community/review",
        "version": "2.0.0",
        "displayName": "Review",
        "description": "A generic review integration.",
        "capabilities": [{
            "kind": "mcp",
            "id": "review",
            "path": "mcp/package.json"
        }],
        "consumers": {
            "some-host": {
                "metadataPath": ".marketplace/consumers/some-host.json"
            }
        }
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();

    assert!(error.contains("product-local Marketplace integration"));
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
fn schema_two_language_server_is_an_explicit_runtime_bound_capability() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "2.0.0",
        "displayName": "Rust Tools",
        "description": "Language support for Rust.",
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
    assert_eq!(
        manifest.languages[0].language_server.as_deref(),
        Some("rust-language-server")
    );
    assert!(manifest.languages[0].has_lsp());
}

#[test]
fn schema_two_rejects_legacy_lsp_flags() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "2.0.0",
        "displayName": "Rust Tools",
        "description": "Language support for Rust.",
        "languages": [{
            "id": "rust",
            "displayName": "Rust",
            "fileExtensions": [".rs"],
            "lsp": true
        }],
        "capabilities": [{
            "kind": "asset",
            "id": "language-assets",
            "path": "language"
        }]
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();
    assert!(error.contains("must use languageServer instead of lsp"));
}

#[test]
fn schema_two_rejects_an_unknown_language_server_capability() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "2.0.0",
        "displayName": "Rust Tools",
        "description": "Language support for Rust.",
        "languages": [{
            "id": "rust",
            "displayName": "Rust",
            "languageServer": "missing-server"
        }],
        "capabilities": [{
            "kind": "asset",
            "id": "language-assets",
            "path": "language"
        }]
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();
    assert!(error.contains("must reference an executable capability"));
}

#[test]
fn schema_two_executables_require_a_runtime() {
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/rust-tools",
        "version": "2.0.0",
        "displayName": "Rust Tools",
        "description": "Language support for Rust.",
        "languages": [{
            "id": "rust",
            "displayName": "Rust",
            "languageServer": "rust-language-server"
        }],
        "capabilities": [{
            "kind": "executable",
            "id": "rust-language-server",
            "path": "server/rust-language-server"
        }]
    }))
    .unwrap();

    let error = manifest.validate().unwrap_err();
    assert!(error.contains("must declare runtime"));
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
fn cli_can_stand_alone_only_in_plugins_with_an_explicit_runtime() {
    let manifest = json!({
        "schemaVersion":2,"packageType":"plugin","source":"thirdParty",
        "id":"community/command","version":"1.0.0","displayName":"Command",
        "description":"A command.",
        "capabilities":[{"kind":"cli","id":"demo","path":"cli/demo","runtime":"node"}]
    });
    let check = |v| {
        serde_json::from_value::<PackageManifest>(v)
            .unwrap()
            .validate()
    };
    check(manifest.clone()).unwrap();
    for (pointer, value) in [
        ("/packageType", json!("skill")),
        ("/capabilities/0/runtime", json!(null)),
        ("/capabilities/0/path", json!("server/demo")),
    ] {
        let mut invalid = manifest.clone();
        *invalid.pointer_mut(pointer).unwrap() = value;
        assert!(check(invalid).is_err());
    }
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
    assert!(error.contains("connector, mcp or cli"));
}

#[test]
fn publication_and_deployment_cover_every_package_family() {
    let workflow = include_str!("../../../.github/workflows/publish.yml");
    assert_eq!(
        workflow
            .matches("for catalog_path in catalog/*/*/*.json src/*/*/*/plugin.json; do")
            .count(),
        2,
        "release mirrors and deployed targets must both enumerate all version manifests"
    );
}

#[test]
fn official_plugin_identity_and_calendar_date_are_release_metadata() {
    let mut example: serde_json::Value = serde_json::to_value(
        crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/plugin/package/plugin.json"),
        )
        .unwrap(),
    )
    .unwrap();
    example["source"] = json!("official");
    example["updatedAt"] = json!("2024-02-29");
    let manifest: PackageManifest = serde_json::from_value(example.clone()).unwrap();
    manifest.validate().unwrap();
    manifest.validate_new_release().unwrap();
    for key in ["developer", "updatedAt"] {
        let mut old = example.clone();
        old.as_object_mut().unwrap().remove(key);
        let manifest: PackageManifest = serde_json::from_value(old).unwrap();
        manifest.validate().unwrap();
        assert!(manifest.validate_new_release().is_err());
    }
    for (key, value) in [
        ("developer", json!(" Example")),
        ("developer", json!("Example\nLabs")),
        ("developer", json!("x".repeat(129))),
        ("updatedAt", json!("2025-02-29")),
        ("updatedAt", json!("2026-1-01")),
        ("updatedAt", json!("0000-01-01")),
    ] {
        let mut invalid = example.clone();
        invalid[key] = value;
        let manifest: PackageManifest = serde_json::from_value(invalid).unwrap();
        assert!(manifest.validate().is_err());
    }
    example["verified"] = json!(true);
    assert!(serde_json::from_value::<PackageManifest>(example).is_err());
}

#[test]
fn retired_asset_families_are_only_for_history() {
    let mut manifest = crate::validate::read_manifest(
        &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../templates/plugin/examples/theme/plugin.json"),
    )
    .unwrap();
    manifest.validate_new_release().unwrap();
    for family in [
        crate::model::PackageType::Theme,
        crate::model::PackageType::Language,
        crate::model::PackageType::Editor,
        crate::model::PackageType::Localization,
    ] {
        manifest.package_type = family;
        assert!(manifest.validate_new_release().is_err());
    }
}
