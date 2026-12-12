use super::validate_repository;
use crate::model::PackageType;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");

    let submissions = validate_repository(&root).unwrap();

    assert_eq!(submissions.len(), 91);
    let catalog: serde_json::Value = serde_json::from_slice(
        &crate::homepage::catalog_data_bytes_from_repository(&submissions, &root).unwrap(),
    )
    .unwrap();
    let packages = catalog.as_array().unwrap();
    assert_eq!(packages.len(), 66);
    let github = packages
        .iter()
        .find(|package| package["id"] == "marketplace/github")
        .unwrap();
    assert_eq!(github["version"], "0.1.0");
    assert_eq!(github["uiTargets"], serde_json::json!(["ide", "agents"]));
    assert_eq!(github["capabilitySummary"], "connector · mcp · skill");
    assert!(packages.iter().all(|package| {
        package["uiTargets"]
            .as_array()
            .is_some_and(|targets| !targets.is_empty())
    }));
    let chat = packages
        .iter()
        .find(|package| package["id"] == "marketplace/chatgpt-web")
        .unwrap();
    assert_eq!(chat["uiTargets"], serde_json::json!(["agents"]));
    let docs = packages
        .iter()
        .find(|package| package["id"] == "marketplace/docs")
        .unwrap();
    assert_eq!(docs["uiTargets"], serde_json::json!(["ide", "agents"]));
    for id in [
        "marketplace/python",
        "marketplace/zig",
        "marketplace/syntax-markdown-basics",
    ] {
        assert_eq!(
            packages.iter().find(|package| package["id"] == id).unwrap()["uiTargets"],
            serde_json::json!(["ide"])
        );
    }
    assert!(
        submissions
            .iter()
            .all(|submission| submission.manifest.id.publisher() == "marketplace")
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.source.to_string() == "official")
            .count(),
        77
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.source.to_string() == "thirdParty")
            .count(),
        14
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Plugin)
            .count(),
        6
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Skill)
            .count(),
        18
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Mcp)
            .count(),
        4
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Language)
            .count(),
        57
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Editor)
            .count(),
        2
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Theme)
            .count(),
        2
    );
}
