use super::validate_repository;
use crate::model::PackageType;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");

    let submissions = validate_repository(&root).unwrap();

    assert_eq!(submissions.len(), 13);
    assert!(
        submissions
            .iter()
            .all(|submission| submission.manifest.id.publisher() == "marketplace")
    );
    assert!(
        submissions
            .iter()
            .all(|submission| submission.manifest.source.to_string() == "official")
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
        2
    );
    assert_eq!(
        submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == PackageType::Mcp)
            .count(),
        0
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
