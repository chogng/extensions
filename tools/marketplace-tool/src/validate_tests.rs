use super::validate_repository;
use crate::model::PackageType;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");

    let submissions = validate_repository(&root).unwrap();

    assert_eq!(submissions.len(), 18);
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
        14
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.source.to_string() == "thirdParty")
            .count(),
        4
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Plugin)
            .count(),
        2
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Skill)
            .count(),
        5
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
        8
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Theme)
            .count(),
        1
    );
}
