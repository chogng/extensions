use super::validate_repository;
use crate::model::PackageType;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");

    let submissions = validate_repository(&root).unwrap();

    assert_eq!(submissions.len(), 27);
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
        20
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.source.to_string() == "thirdParty")
            .count(),
        7
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Plugin)
            .count(),
        4
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Skill)
            .count(),
        9
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Mcp)
            .count(),
        2
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Language)
            .count(),
        9
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Editor)
            .count(),
        1
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Theme)
            .count(),
        1
    );
}
