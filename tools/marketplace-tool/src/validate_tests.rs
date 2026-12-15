use std::collections::BTreeMap;
use std::path::Path;

use serde_json::Value;
use serde_json::json;

use super::validate_repository;
use crate::model::PackageManifest;
use crate::model::PackageSource;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let repository = validate_repository(&root).unwrap();
    let submissions = repository.submissions;
    let mut ranked: Vec<_> = submissions
        .iter()
        .filter_map(|entry| {
            entry.recommendation_rank.inspect(|&rank| {
                assert_eq!(
                    entry.signed_metadata()["marketplaceListing"]["recommendationRank"],
                    rank
                );
            })
        })
        .collect();
    ranked.sort_unstable();
    assert_eq!(ranked, (1..=ranked.len() as u32).collect::<Vec<_>>());
    assert!(
        super::apply_recommendations("ash/example\nash/example", &mut [])
            .unwrap_err()
            .contains("duplicate")
    );
    assert!(super::apply_recommendations("ash/missing", &mut []).is_err());
    let catalog = crate::homepage::catalog_data_bytes(&submissions);
    let cards: Vec<Value> = serde_json::from_slice(&catalog).unwrap();

    assert!(
        cards
            .iter()
            .all(|card| matches!(card["packageType"].as_str(), Some("plugin" | "skill")))
    );
    for (name, category) in [
        ("aurora-theme", "theme"),
        ("css", "language"),
        ("ash-language-fr", "localization"),
        ("keymap-sublime", "editor"),
    ] {
        let card = cards
            .iter()
            .find(|c| c["id"] == format!("ash/{name}"))
            .unwrap();
        assert_eq!(card["packageType"], "plugin");
        assert_eq!(card["assetTypes"], json!([category]));
        assert!(card["searchText"].as_str().unwrap().contains(category));
    }
    for (old, new) in [
        (
            "marketplace/chrome-devtools-mcp",
            "marketplace/chrome-devtools",
        ),
        (
            "marketplace/playwright-mcp",
            "marketplace/playwright-browser",
        ),
    ] {
        assert!(!cards.iter().any(|card| card["id"] == old));
        let card = cards.iter().find(|card| card["id"] == new).unwrap();
        assert_eq!(card["packageType"], "plugin");
        assert_eq!(card["capabilitySummary"], "mcp");
    }

    let cli = submissions
        .iter()
        .find(|s| {
            s.manifest.id.to_string() == "ash/playwright-cli"
                && s.manifest.version.to_string() == "0.1.26"
        })
        .unwrap();
    let signed = cli.signed_metadata();
    assert_eq!(signed["marketplaceCli"], json!(["playwright-cli"]));
    let caps = &signed["marketplaceCatalog"]["manifest"]["capabilities"];
    assert_eq!(caps[0]["kind"], "executable");
    assert_eq!(caps[0]["runtime"], "node");
    assert_eq!(caps[1]["kind"], "skill");
    assert!(
        cards
            .iter()
            .any(|c| c["id"] == "ash/playwright-cli" && c["packageType"] == "plugin")
    );
    for retired in ["ash/playwright", "ash/playwright-interactive"] {
        assert!(!cards.iter().any(|c| c["id"] == retired));
    }

    let mut latest_manifests = BTreeMap::<_, &PackageManifest>::new();
    for submission in submissions.iter().filter(|s| !s.revoked && !s.unlisted) {
        let manifest = &submission.manifest;
        latest_manifests
            .entry(manifest.id.to_string())
            .and_modify(|latest| {
                if manifest.version > latest.version {
                    *latest = manifest;
                }
            })
            .or_insert(manifest);
    }

    for card in &cards {
        let id = card["id"].as_str().expect("catalog card must have an ID");
        let manifest = latest_manifests
            .remove(id)
            .unwrap_or_else(|| panic!("unexpected or duplicate catalog card for {id}"));
        assert_eq!(card["developer"], json!(manifest.developer));
        assert_eq!(card["updatedAt"], json!(manifest.updated_at));
        assert_eq!(card["description"], json!(manifest.description));
        assert_eq!(card["overview"], json!(manifest.overview));
        assert_eq!(card["externalUrl"], json!(manifest.homepage));
        assert_eq!(
            card["showDownloadCount"],
            manifest.show_download_count.unwrap_or(true)
        );
        assert_eq!(card["version"], json!(manifest.version), "{id} version");
        assert_eq!(card["source"], json!(manifest.source), "{id} source");
        assert_eq!(
            card["packageType"],
            json!(manifest.package_type),
            "{id} packageType"
        );
        let ui_targets = manifest.ui_targets.as_ref().map(|targets| json!(targets));
        assert_eq!(card.get("uiTargets"), ui_targets.as_ref(), "{id} uiTargets");
        let icon = manifest.icon.as_ref().map(|_| {
            json!(format!(
                "targets/packages/{id}/{}/icon.svg",
                manifest.version
            ))
        });
        assert_eq!(card["iconUrl"], icon.unwrap_or(Value::Null));
        let kinds: Vec<_> = manifest
            .capabilities
            .iter()
            .map(|c| c.kind.to_string())
            .collect();
        assert_eq!(
            card["capabilityCount"],
            kinds.len(),
            "{id} capability count"
        );
        assert_eq!(
            card["capabilitySummary"],
            kinds.join(" · "),
            "{id} capability summary"
        );
    }
    assert!(
        latest_manifests.is_empty(),
        "missing catalog cards for {:?}",
        latest_manifests.keys().collect::<Vec<_>>()
    );
}

#[test]
fn ash_packages_have_one_discoverable_identity_and_retain_historical_targets() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let releases = validate_repository(&root).unwrap().submissions;
    for (id, version, count) in [
        ("ash/docs", "0.10.1", 3),
        ("ash/sheets", "0.5.1", 2),
        ("ash/slides", "0.5.1", 5),
    ] {
        let package = releases
            .iter()
            .find(|s| s.manifest.id.to_string() == id && s.manifest.version.to_string() == version)
            .unwrap();
        let signed = package.signed_metadata();
        let downloads = signed["marketplaceMcpDownloads"].as_array().unwrap();
        assert_eq!(downloads.len(), count);
        for options in downloads {
            for file in options.as_array().unwrap() {
                assert!(file["sizeBytes"].as_u64().is_some_and(|n| n > 0));
                assert_eq!(file["sha256"].as_str().unwrap().len(), 64);
                assert!(file.get("wheel").is_none());
            }
        }
    }
    for release in releases.iter().filter(|s| !s.revoked && !s.unlisted) {
        let manifest = &release.manifest;
        if manifest.source == PackageSource::Official {
            assert_eq!(manifest.id.publisher(), "ash", "{}", manifest.id);
            assert_eq!(
                release.signed_metadata()["marketplaceListing"]["developer"],
                "Ash"
            );
        }
    }
    for release in releases.iter().filter(|s| s.unlisted && !s.revoked) {
        assert_eq!(release.signed_metadata()["marketplaceUnlisted"], true);
        let name = release.manifest.id.name();
        let current = if name == "playwright" {
            "ash/playwright-cli".to_owned()
        } else {
            format!("ash/{name}")
        };
        assert!(releases.iter().any(|s| s.manifest.id.to_string() == current
            && !s.revoked
            && !s.unlisted
            && s.signed_metadata()["marketplaceListing"]["developer"] == "Ash"));
    }
}

#[test]
fn agent_plugins_discover_fixed_components_and_reject_duplicate_declarations() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    let path = root.join("plugin.json");
    let mut plugin = json!({
        "$schema":crate::agent::SCHEMA, "name":"sample","version":"1.2.3",
        "description":"A sample plugin.", "license":"MIT",
        "extensions":{(crate::agent::NAMESPACE):{
            "publisher":"marketplace","packageType":"plugin","source":"thirdParty","displayName":"Sample"
        }}
    });
    std::fs::write(&path, plugin.to_string()).unwrap();
    for file in ["README.md", "LICENSE"] {
        std::fs::write(root.join(file), "Sample").unwrap();
    }
    std::fs::create_dir_all(root.join("skills/sample")).unwrap();
    std::fs::write(root.join("skills/sample/SKILL.md"), "Sample").unwrap();
    std::fs::write(
        root.join("mcp.json"),
        json!({
            "$schema":crate::agent::MCP_SCHEMA,
            "mcpServers":{"second":{"type":"streamable-http","url":"https://example.org/two"},
                          "first":{"type":"streamable-http","url":"https://example.org/one"}}
        })
        .to_string(),
    )
    .unwrap();
    let manifest = super::read_manifest(&path).unwrap();
    assert_eq!(manifest.id.to_string(), "marketplace/sample");
    assert_eq!(
        manifest
            .capabilities
            .iter()
            .map(|c| (c.id.as_str(), c.path.as_str()))
            .collect::<Vec<_>>(),
        [
            ("sample", "skills/sample"),
            ("first", "mcp.json"),
            ("second", "mcp.json")
        ]
    );
    crate::package::load_package(root, &manifest).unwrap();
    plugin["extensions"][crate::agent::NAMESPACE]["capabilities"] =
        json!([{"kind":"mcp","id":"other","path":"other.json"}]);
    std::fs::write(&path, plugin.to_string()).unwrap();
    assert!(
        super::read_manifest(&path)
            .unwrap_err()
            .contains("discovered")
    );
    plugin["schemaVersion"] = json!(2);
    std::fs::write(&path, plugin.to_string()).unwrap();
    assert!(
        super::read_manifest(&path)
            .unwrap_err()
            .contains("schemaVersion")
    );
}
