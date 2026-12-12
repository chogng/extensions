use std::collections::BTreeMap;
use std::path::Path;

use serde_json::Value;
use serde_json::json;

use super::validate_repository;
use crate::model::PackageManifest;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let repository = validate_repository(&root).unwrap();
    let submissions = repository.submissions;
    let catalog = crate::homepage::catalog_data_bytes(&submissions);
    let cards: Vec<Value> = serde_json::from_slice(&catalog).unwrap();

    let mut latest_manifests = BTreeMap::<_, &PackageManifest>::new();
    for submission in submissions.iter().filter(|s| !s.revoked) {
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

    let mut cards_by_id = BTreeMap::new();
    for card in &cards {
        let id = card["id"].as_str().expect("catalog card must have an ID");
        let manifest = latest_manifests
            .remove(id)
            .unwrap_or_else(|| panic!("unexpected or duplicate catalog card for {id}"));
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
        cards_by_id.insert(id, card);
    }
    assert!(
        latest_manifests.is_empty(),
        "missing catalog cards for {:?}",
        latest_manifests.keys().collect::<Vec<_>>()
    );

    for (id, targets) in [
        ("marketplace/github", json!(["ide", "agents"])),
        ("marketplace/chatgpt-web", json!(["agents"])),
        ("marketplace/docs", json!(["ide", "agents"])),
        ("marketplace/python", json!(["ide"])),
        ("marketplace/zig", json!(["ide"])),
        ("marketplace/syntax-markdown-basics", json!(["ide"])),
    ] {
        let card = cards_by_id
            .get(id)
            .unwrap_or_else(|| panic!("missing catalog card for {id}"));
        assert_eq!(card["uiTargets"], targets, "{id} uiTargets");
    }

    let github_capabilities = cards_by_id["marketplace/github"]["capabilitySummary"]
        .as_str()
        .expect("GitHub catalog card must summarize capabilities");
    for kind in ["connector", "mcp", "skill"] {
        assert!(
            github_capabilities.split(" · ").any(|item| item == kind),
            "GitHub catalog card must list {kind}"
        );
    }
}
