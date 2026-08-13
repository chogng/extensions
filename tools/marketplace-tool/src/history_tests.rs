use super::TrustedRootChange;
use super::check_release_history;
use super::plugin_version_root;
use std::fs;
use std::path::Path;
use std::process::Command;

#[test]
fn plugin_changes_are_grouped_by_immutable_version_root() {
    assert_eq!(
        plugin_version_root("plugins/chogng/review/1.2.3/skills/review/SKILL.md").unwrap(),
        Some("plugins/chogng/review/1.2.3".to_owned())
    );
    assert_eq!(plugin_version_root("docs/publishing.md").unwrap(), None);
}

#[test]
fn plugin_changes_must_live_below_a_version_directory() {
    assert!(plugin_version_root("plugins/chogng/review").is_err());
}

#[test]
fn history_rejects_mutating_a_version_present_in_the_base_revision() {
    let root = tempfile::TempDir::new().unwrap();
    let version = root.path().join("plugins/chogng/review/1.0.0");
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

    assert!(error.contains("immutable"));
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
