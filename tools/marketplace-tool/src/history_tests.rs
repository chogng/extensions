use super::TrustedRootChange;
use super::check_release_history;
use std::fs;
use std::path::Path;
use std::process::Command;

use crate::layout::ReleasePaths;
use crate::model::PackageManifest;
use crate::model::PackageType;
use crate::package::load_package;

#[test]
fn either_half_of_a_release_resolves_to_the_same_paths_for_every_family() {
    for kind in PackageType::all() {
        let family = kind.family_directory();
        let source = format!("src/{family}/review/1.2.3-beta.1");
        let catalog = format!("catalog/{family}/review/1.2.3-beta.1.json");
        let release = ReleasePaths::from_git_path(&format!("{source}/nested/file"))
            .unwrap()
            .unwrap();
        assert_eq!(release.source, source);
        assert_eq!(release.catalog, catalog);
        assert_eq!(
            ReleasePaths::from_git_path(&catalog).unwrap(),
            Some(release)
        );
    }
    for path in [
        "docs/publishing.md",
        "src/README.md",
        "src/languages/README.md",
    ] {
        assert_eq!(ReleasePaths::from_git_path(path).unwrap(), None);
    }
}

#[test]
fn malformed_release_paths_are_rejected() {
    for path in [
        "src/plugins/review",
        "src/plugins/../1.0.0/x",
        "catalog/plugins/review/notes.txt",
        "catalog/unknown/review/1.0.0.json",
        "catalog/plugins/review/1.0.0.json/x",
        "catalog/plugins/review/invalid.json",
    ] {
        assert!(ReleasePaths::from_git_path(path).is_err(), "{path}");
    }
}

#[test]
fn history_requires_bilingual_copy_only_for_new_official_plugins() {
    let root = test_repo();
    let repo = root.path();
    let catalog = repo.join("catalog/plugins/example-integration");
    fs::create_dir_all(&catalog).unwrap();
    let mut manifest: serde_json::Value =
        serde_json::from_str(include_str!("../../../templates/plugin/catalog.json")).unwrap();
    manifest["source"] = serde_json::json!("official");
    let mut legacy = manifest.clone();
    legacy["version"] = serde_json::json!("0.0.1");
    legacy["description"] = legacy["description"]["en"].take();
    legacy.as_object_mut().unwrap().remove("overview");
    fs::write(catalog.join("0.0.1.json"), legacy.to_string()).unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "legacy"]);
    let base = git(repo, &["rev-parse", "HEAD"]);

    let path = catalog.join("0.1.0.json");
    let mut english = manifest.clone();
    for field in ["description", "overview"] {
        english[field].as_object_mut().unwrap().remove("zh-CN");
    }
    fs::write(&path, english.to_string()).unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "missing translation"]);
    let check = || check_release_history(repo, base.trim(), TrustedRootChange::Reject);
    assert!(check().unwrap_err().contains("zh-CN"));
    fs::write(path, manifest.to_string()).unwrap();
    git(repo, &["commit", "-am", "add translation"]);
    check().unwrap();
}

#[test]
fn history_rejects_mutating_a_version_present_in_the_base_revision() {
    let root = test_repo();
    let version = root.path().join("src/plugins/review/1.0.0");
    fs::create_dir_all(&version).unwrap();
    fs::write(version.join("README.md"), "published").unwrap();
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "published"]);
    let base = git(root.path(), &["rev-parse", "HEAD"]);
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
fn moving_a_published_file_still_checks_the_original_release() {
    let root = test_repo();
    let repo = root.path();
    let version = repo.join("src/skills/review/1.0.0");
    fs::create_dir_all(&version).unwrap();
    fs::write(version.join("README.md"), "published").unwrap();
    fs::write(version.join("LICENSE"), "MIT").unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "publish"]);
    git(
        repo,
        &["mv", "src/skills/review/1.0.0/README.md", "notes.md"],
    );
    git(repo, &["commit", "-m", "move published file"]);
    let error = check_release_history(repo, "HEAD^", TrustedRootChange::Reject).unwrap_err();
    assert!(error.contains("cannot be overwritten"), "{error}");
}

#[test]
fn history_allows_deleting_only_after_an_exact_revocation() {
    let root = test_repo();
    let version = root.path().join("src/skills/review/1.0.0");
    let catalog = root.path().join("catalog/skills/review/1.0.0.json");
    fs::create_dir_all(version.join("skill")).unwrap();
    fs::create_dir_all(catalog.parent().unwrap()).unwrap();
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
    git(root.path(), &["add", "."]);
    git(root.path(), &["commit", "-m", "published"]);
    let base = git(root.path(), &["rev-parse", "HEAD"]);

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

fn test_repo() -> tempfile::TempDir {
    let root = tempfile::TempDir::new().unwrap();
    let repo = root.path();
    git(repo, &["init"]);
    git(repo, &["config", "user.name", "Marketplace Test"]);
    git(
        repo,
        &["config", "user.email", "marketplace@example.invalid"],
    );
    fs::create_dir(repo.join("revocations")).unwrap();
    fs::write(
        repo.join("revocations/revocations.json"),
        br#"{"schemaVersion":1,"revoked":[]}"#,
    )
    .unwrap();
    root
}

fn git(root: &Path, arguments: &[&str]) -> String {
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
