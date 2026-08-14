use super::TrustedRootChange;
use super::catalog_manifest_path;
use super::check_release_history;
use super::package_version_root;
use std::fs;
use std::path::Path;
use std::process::Command;

use crate::model::PackageManifest;
use crate::package::load_package;

#[test]
fn package_changes_are_grouped_by_version_root() {
    assert_eq!(
        package_version_root("src/plugins/review/1.2.3/skills/review/SKILL.md").unwrap(),
        Some("src/plugins/review/1.2.3".to_owned())
    );
    assert_eq!(
        package_version_root("src/languages/rust/1.2.3/language/package.json").unwrap(),
        Some("src/languages/rust/1.2.3".to_owned())
    );
    assert_eq!(
        package_version_root("src/skills/review/1.2.3/skill/SKILL.md").unwrap(),
        Some("src/skills/review/1.2.3".to_owned())
    );
    assert_eq!(
        package_version_root("src/mcp/example/1.2.3/mcp/package.json").unwrap(),
        Some("src/mcp/example/1.2.3".to_owned())
    );
    assert_eq!(
        package_version_root("src/themes/aurora/1.2.3/theme/package.json").unwrap(),
        Some("src/themes/aurora/1.2.3".to_owned())
    );
    assert_eq!(package_version_root("docs/publishing.md").unwrap(), None);
    assert_eq!(
        package_version_root("src/languages/README.md").unwrap(),
        None
    );
}

#[test]
fn package_changes_must_live_below_a_version_directory() {
    assert!(package_version_root("src/plugins/review").is_err());
}

#[test]
fn catalog_manifests_are_independently_versioned() {
    assert_eq!(
        catalog_manifest_path("catalog/plugins/review/1.2.3.json").unwrap(),
        Some("catalog/plugins/review/1.2.3.json".to_owned())
    );
    assert_eq!(
        catalog_manifest_path("catalog/languages/rust/1.2.3.json").unwrap(),
        Some("catalog/languages/rust/1.2.3.json".to_owned())
    );
    assert_eq!(
        catalog_manifest_path("catalog/skills/review/1.2.3.json").unwrap(),
        Some("catalog/skills/review/1.2.3.json".to_owned())
    );
    assert_eq!(
        catalog_manifest_path("catalog/mcp/example/1.2.3.json").unwrap(),
        Some("catalog/mcp/example/1.2.3.json".to_owned())
    );
    assert_eq!(
        catalog_manifest_path("catalog/themes/aurora/1.2.3.json").unwrap(),
        Some("catalog/themes/aurora/1.2.3.json".to_owned())
    );
    assert!(catalog_manifest_path("catalog/plugins/review/notes.txt").is_err());
}

#[test]
fn history_rejects_mutating_a_version_present_in_the_base_revision() {
    let root = tempfile::TempDir::new().unwrap();
    let version = root.path().join("src/plugins/review/1.0.0");
    fs::create_dir_all(&version).unwrap();
    fs::create_dir_all(root.path().join("revocations")).unwrap();
    fs::write(version.join("README.md"), "published").unwrap();
    fs::write(
        root.path().join("revocations/revocations.json"),
        br#"{"schemaVersion":1,"revoked":[]}"#,
    )
    .unwrap();
    git(root.path(), &["init"]);
    git(root.path(), &["config", "user.name", "Marketplace Test"]);
    git(
        root.path(),
        &["config", "user.email", "marketplace@example.invalid"],
    );
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "published"]);
    let base = git_output(root.path(), &["rev-parse", "HEAD"]);
    fs::write(version.join("README.md"), "rewritten").unwrap();
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "rewrite"]);

    let error = check_release_history(
        root.path(),
        base.trim(),
        TrustedRootChange::AllowReviewedRotation,
    )
    .unwrap_err();

    assert!(error.contains("cannot be overwritten"));
}

#[test]
fn history_allows_deleting_only_after_an_exact_revocation() {
    let root = tempfile::TempDir::new().unwrap();
    let version = root.path().join("src/skills/review/1.0.0");
    let catalog = root.path().join("catalog/skills/review/1.0.0.json");
    fs::create_dir_all(version.join("skill")).unwrap();
    fs::create_dir_all(catalog.parent().unwrap()).unwrap();
    fs::create_dir_all(root.path().join("revocations")).unwrap();
    fs::write(version.join("README.md"), "published").unwrap();
    fs::write(version.join("LICENSE"), "MIT").unwrap();
    fs::write(version.join("skill/SKILL.md"), "# Review\n").unwrap();
    let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
        "schemaVersion": 2,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "marketplace/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "license": "MIT",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    }))
    .unwrap();
    manifest.validate().unwrap();
    fs::write(&catalog, serde_json::to_vec_pretty(&manifest).unwrap()).unwrap();
    let digest = load_package(&version, &manifest)
        .unwrap()
        .digest
        .to_string();
    fs::write(
        root.path().join("revocations/revocations.json"),
        br#"{"schemaVersion":1,"revoked":[]}"#,
    )
    .unwrap();
    git(root.path(), &["init"]);
    git(root.path(), &["config", "user.name", "Marketplace Test"]);
    git(
        root.path(),
        &["config", "user.email", "marketplace@example.invalid"],
    );
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "published"]);
    let base = git_output(root.path(), &["rev-parse", "HEAD"]);

    fs::remove_dir_all(&version).unwrap();
    fs::remove_file(&catalog).unwrap();
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "delete without revocation"]);
    let error = check_release_history(
        root.path(),
        base.trim(),
        TrustedRootChange::AllowReviewedRotation,
    )
    .unwrap_err();
    assert!(error.contains("must be revoked"));

    fs::write(
        root.path().join("revocations/revocations.json"),
        serde_json::to_vec(&serde_json::json!({
            "schemaVersion": 1,
            "revoked": [{
                "id": "marketplace/review",
                "version": "1.0.0",
                "digest": "sha256:0000000000000000000000000000000000000000000000000000000000000000"
            }]
        }))
        .unwrap(),
    )
    .unwrap();
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "revoke deleted version"]);

    let error = check_release_history(
        root.path(),
        base.trim(),
        TrustedRootChange::AllowReviewedRotation,
    )
    .unwrap_err();
    assert!(error.contains(&digest));

    fs::write(
        root.path().join("revocations/revocations.json"),
        serde_json::to_vec(&serde_json::json!({
            "schemaVersion": 1,
            "revoked": [{
                "id": "marketplace/review",
                "version": "1.0.0",
                "digest": digest
            }]
        }))
        .unwrap(),
    )
    .unwrap();
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "--amend", "--no-edit"]);

    check_release_history(
        root.path(),
        base.trim(),
        TrustedRootChange::AllowReviewedRotation,
    )
    .unwrap();
}

fn git(root: &Path, arguments: &[&str]) {
    let output = Command::new("git")
        .arg("-C")
        .arg(root)
        .args(arguments)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
}

fn git_output(root: &Path, arguments: &[&str]) -> String {
    let output = Command::new("git")
        .arg("-C")
        .arg(root)
        .args(arguments)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout).unwrap()
}
