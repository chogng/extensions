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
fn ash_plugins_and_skills_have_one_discoverable_identity_and_retain_historical_targets() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let releases = validate_repository(&root).unwrap().submissions;
    for name in [
        "github",
        "linear",
        "docs",
        "chatgpt-web",
        "chronicle",
        "claude-frontend-design",
        "code-review",
        "codex-superpowers-verification",
        "commit",
        "playwright",
        "playwright-interactive",
        "plugin-starter",
        "xai-cloudflare-workers",
    ] {
        let current = format!("ash/{name}");
        let historical = format!("marketplace/{name}");
        assert!(releases.iter().any(|s| s.manifest.id.to_string() == current
            && !s.revoked
            && !s.unlisted
            && s.signed_metadata()["marketplaceListing"]["developer"] == "Ash"));
        let previous: Vec<_> = releases
            .iter()
            .filter(|s| s.manifest.id.to_string() == historical && !s.revoked)
            .collect();
        assert!(!previous.is_empty());
        for release in previous {
            assert_eq!(release.signed_metadata()["marketplaceUnlisted"], true);
        }
    }
}
