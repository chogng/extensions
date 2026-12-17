use super::TrustedRootChange;
use super::check_release_history;
use super::validate_changed;
use std::fs;
use std::path::Path;
use std::process::Command;

use crate::layout::ReleasePaths;
use crate::model::PackageManifest;
use crate::model::PackageType;
use crate::package::load_package;
use crate::validate::validate_selected;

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
            ReleasePaths::from_selector(&format!("{family}/review/1.2.3-beta.1")).unwrap(),
            release
        );
        assert_eq!(
            ReleasePaths::from_git_path(&catalog).unwrap(),
            Some(release)
        );
    }
    for path in ["PUBLISH.md", "src/README.md", "src/languages/README.md"] {
        assert_eq!(ReleasePaths::from_git_path(path).unwrap(), None);
    }
}

#[test]
fn malformed_release_paths_are_rejected() {
    for selector in [
        "plugins/review",
        "unknown/review/1.0.0",
        "plugins/../1.0.0",
        "plugins/review/1.0.0/nested",
        "plugins/review/1.0.0.json",
        "/plugins/review/1.0.0",
        "plugins/bad\\name/1.0.0",
    ] {
        assert!(ReleasePaths::from_selector(selector).is_err(), "{selector}");
    }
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
fn unregistered_catalogs_cannot_be_submitted_as_archives() {
    let root = test_repo();
    let repo = root.path();
    let add_legacy = |name| {
        let release = add_skill(repo, name);
        let path = repo.join(&release.catalog);
        let mut manifest: serde_json::Value =
            serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
        manifest["license"] = serde_json::json!("MIT");
        fs::write(path, manifest.to_string()).unwrap();
        release
    };
    let old = add_legacy("published");
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "published with a catalog license"]);
    assert!(
        validate_selected(repo, &[old])
            .unwrap_err()
            .contains("immutable archive")
    );
    add_agent_skill(repo, "current");
    validate_changed(repo, "HEAD").unwrap();

    let draft = add_legacy("draft");
    let error = validate_changed(repo, "HEAD").unwrap_err();
    assert!(
        error.contains(&draft.catalog) && error.contains("require plugin.json"),
        "{error}"
    );
    git(repo, &["add", "."]);
    git(
        repo,
        &["commit", "-m", "new release with a catalog license"],
    );
    let error = check_release_history(repo, "HEAD^", TrustedRootChange::Reject).unwrap_err();
    assert!(error.contains("require plugin.json"), "{error}");
}

#[test]
fn publication_uses_the_manifest_commit_in_utc_and_registered_provenance() {
    let root = test_repo();
    let repo = root.path();
    let dir = repo.join("src/plugins/playwright-cli/0.1.27");
    fs::create_dir_all(&dir).unwrap();
    let path = dir.join("plugin.json");
    let mut source: serde_json::Value = serde_json::from_str(include_str!(
        "../../../templates/plugin/package/plugin.json"
    ))
    .unwrap();
    source["name"] = serde_json::json!("playwright-cli");
    fs::write(
        dir.join("mcp.json"),
        include_str!("../../../templates/plugin/package/mcp.json"),
    )
    .unwrap();
    source["version"] = serde_json::json!("0.1.27");
    fs::write(&path, source.to_string()).unwrap();
    git(repo, &["add", "."]);
    assert!(
        Command::new("git")
            .current_dir(repo)
            .env("GIT_COMMITTER_DATE", "2024-02-28T22:30:00-05:00")
            .args(["commit", "-qm", "plugin"])
            .status()
            .unwrap()
            .success()
    );
    git(repo, &["commit", "--allow-empty", "-m", "unrelated"]);
    let manifest = crate::validate::read_manifest(&path).unwrap();
    assert_eq!(manifest.id.to_string(), "ash/playwright-cli");
    assert_eq!(manifest.source, crate::model::PackageSource::ThirdParty);
    assert_eq!(manifest.updated_at.as_deref(), Some("2024-02-29"));
}

#[test]
fn deleted_plugin_uses_its_original_owner_registration() {
    let root = test_repo();
    let repo = root.path();
    let version = "src/plugins/retired/0.1.0";
    let dir = repo.join(version);
    fs::create_dir_all(&dir).unwrap();
    fs::write(dir.join("README.md"), "Retired").unwrap();
    fs::write(dir.join("LICENSE"), "MIT").unwrap();
    fs::write(
        dir.join("plugin.json"),
        r#"{
        "id":"retired", "version":"0.1.0", "type":"plugin", "name":"Retired",
        "author":"Ash", "supported_windows":["agents"], "summary":"Read tasks.",
        "description":"Read tasks from a remote service.", "api_url":"https://example.org",
        "mcp_url":"https://example.org/mcp", "auth":"oauth", "tools":[]
    }"#,
    )
    .unwrap();
    let policy = repo.join("policy/plugin-owners.json");
    fs::write(
        &policy,
        r#"{"retired":{"publisher":"ash","source":"official"}}"#,
    )
    .unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-qm", "publish"]);
    fs::remove_file(policy).unwrap();
    fs::remove_dir_all(dir).unwrap();
    let package =
        super::deleted_package(repo, "HEAD", version, "catalog/plugins/retired/0.1.0.json")
            .unwrap();
    assert_eq!(package.id.to_string(), "ash/retired");
}

#[test]
fn history_requires_english_strings_for_new_plugins() {
    let root = test_repo();
    let repo = root.path();
    let catalog = repo.join("catalog/plugins/example-integration");
    fs::create_dir_all(&catalog).unwrap();
    let mut manifest: serde_json::Value = serde_json::to_value(
        crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/plugin/package/plugin.json"),
        )
        .unwrap(),
    )
    .unwrap();
    manifest["source"] = serde_json::json!("official");
    let mut legacy = manifest.clone();
    legacy["version"] = serde_json::json!("0.0.1");
    legacy["description"] = legacy["description"]["en"].take();
    for key in ["overview", "developer", "updatedAt"] {
        legacy.as_object_mut().unwrap().remove(key);
    }
    fs::write(catalog.join("0.0.1.json"), legacy.to_string()).unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "legacy"]);
    let base = git(repo, &["rev-parse", "HEAD"]);

    let path = repo.join("src/plugins/github/0.1.0/plugin.json");
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    let mut manifest: serde_json::Value = serde_json::from_str(include_str!(
        "../../../templates/plugin/package/plugin.json"
    ))
    .unwrap();
    manifest["name"] = serde_json::json!("github");
    manifest["author"]["name"] = serde_json::json!("Ash");
    fs::write(
        path.with_file_name("mcp.json"),
        include_str!("../../../templates/plugin/package/mcp.json"),
    )
    .unwrap();
    let mut localized = manifest.clone();
    for field in ["description", "displayName"] {
        localized[field] =
            serde_json::json!({"en":manifest[field],"zh-CN":format!("翻译 {field}")});
    }
    fs::write(&path, localized.to_string()).unwrap();
    assert!(
        validate_changed(repo, base.trim())
            .unwrap_err()
            .contains("English string")
    );
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "inline translation"]);
    let check = || check_release_history(repo, base.trim(), TrustedRootChange::Reject);
    assert!(check().unwrap_err().contains("English string"));
    fs::write(path, manifest.to_string()).unwrap();
    git(repo, &["commit", "-am", "English strings"]);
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
    assert!(
        validate_changed(root.path(), base.trim())
            .unwrap_err()
            .contains("cannot be overwritten")
    );
}

const ENTRY: &str = "src/plugins/review/1.0.0/server/review.py";
const MANIFEST: &str = "catalog/plugins/review/1.0.0.json";
const README: &str = "src/plugins/review/1.0.0/README.md";

fn stdio_submission() -> tempfile::TempDir {
    let root = test_repo();
    let repo = root.path();
    // Exercise index-only mode changes on both Windows and Unix.
    git(repo, &["config", "core.filemode", "false"]);
    let source = repo.join("src/plugins/review/1.0.0");
    fs::create_dir_all(source.join("server")).unwrap();
    fs::create_dir_all(source.join("mcp")).unwrap();
    fs::create_dir_all(repo.join(MANIFEST).parent().unwrap()).unwrap();
    fs::write(source.join("LICENSE"), "MIT").unwrap();
    fs::write(repo.join(README), "Review").unwrap();
    fs::write(repo.join(ENTRY), "#!/usr/bin/env python3\n").unwrap();
    fs::write(
        source.join("mcp/review.json"),
        r#"{"schemaVersion":1,"transport":"stdio","command":"server/review.py"}"#,
    )
    .unwrap();
    fs::write(
        repo.join(MANIFEST),
        serde_json::json!({
            "schemaVersion":2,"packageType":"plugin","source":"thirdParty",
            "id":"marketplace/review","version":"1.0.0","displayName":"Review",
            "description":"Review a change.","license":"MIT",
            "capabilities":[{"kind":"mcp","id":"review","path":"mcp/review.json"}]
        })
        .to_string(),
    )
    .unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "unpublishable command"]);
    root
}

#[test]
fn published_commands_are_read_only_even_for_mode_changes() {
    let root = stdio_submission();
    let repo = root.path();
    git(repo, &["update-index", "--chmod=+x", ENTRY]);
    git(repo, &["commit", "-m", "change mode"]);
    assert!(
        check_release_history(repo, "HEAD^", TrustedRootChange::Reject)
            .unwrap_err()
            .contains("cannot be overwritten")
    );
}

#[test]
fn stdio_mode_repair_rejects_any_other_release_change() {
    for path in [ENTRY, MANIFEST, README, "src/plugins/review/1.0.0/extra"] {
        let root = stdio_submission();
        let repo = root.path();
        fs::write(repo.join(path), "different bytes").unwrap();
        git(repo, &["add", "."]);
        git(repo, &["update-index", "--chmod=+x", ENTRY]);
        git(repo, &["commit", "-m", "mixed changes"]);
        let error = check_release_history(repo, "HEAD^", TrustedRootChange::Reject).unwrap_err();
        assert!(error.contains("cannot be overwritten"), "{path}: {error}");
        let error = validate_changed(repo, "HEAD^").unwrap_err();
        assert!(error.contains("cannot be overwritten"), "{path}: {error}");
    }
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
fn committed_history_and_worktree_check_their_own_revocations() {
    let root = test_repo();
    let repo = root.path();
    let path = repo.join("revocations/revocations.json");
    let empty = fs::read(&path).unwrap();
    let revoked = serde_json::json!({
        "schemaVersion": 1,
        "revoked": [{
            "id": "ash/syntax-example",
            "version": "1.0.3",
            "digest": format!("sha256:{}", "0".repeat(64))
        }]
    });
    fs::write(&path, revoked.to_string()).unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "revoked"]);
    fs::write(&path, empty).unwrap();
    check_release_history(repo, "HEAD", TrustedRootChange::Reject).unwrap();
    assert!(
        validate_changed(repo, "HEAD")
            .unwrap_err()
            .contains("append-only")
    );
    git(repo, &["commit", "-am", "remove revocation"]);
    fs::write(&path, revoked.to_string()).unwrap();
    assert!(
        check_release_history(repo, "HEAD^", TrustedRootChange::Reject)
            .unwrap_err()
            .contains("append-only")
    );
}

#[test]
fn history_allows_deleting_only_after_an_exact_revocation() {
    let root = test_repo();
    let paths = add_skill(root.path(), "review");
    let version = root.path().join(paths.source);
    let catalog = root.path().join(paths.catalog);
    let manifest = crate::validate::read_manifest(&catalog).unwrap();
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
    assert!(
        validate_changed(root.path(), base.trim())
            .unwrap_err()
            .contains("must be revoked")
    );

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
    // Switching to plugin.json cannot resurrect the same revoked identity.
    add_agent_skill(root.path(), "review");
    assert!(
        validate_changed(root.path(), "HEAD")
            .unwrap_err()
            .contains("cannot be reused")
    );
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
    fs::create_dir(repo.join("policy")).unwrap();
    fs::write(repo.join("policy/allowed-publishers.txt"), "marketplace\n").unwrap();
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

fn add_skill(repo: &Path, name: &str) -> ReleasePaths {
    let paths = ReleasePaths::from_selector(&format!("skills/{name}/1.0.0")).unwrap();
    let version = repo.join(&paths.source);
    let catalog = repo.join(&paths.catalog);
    fs::create_dir_all(version.join("skill")).unwrap();
    fs::create_dir_all(catalog.parent().unwrap()).unwrap();
    fs::write(version.join("README.md"), "published").unwrap();
    fs::write(version.join("LICENSE"), "MIT").unwrap();
    fs::write(version.join("skill/SKILL.md"), "# Review\n").unwrap();
    let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
        "schemaVersion": 2,
        "packageType": "skill",
        "source": "thirdParty",
        "id": format!("marketplace/{name}"),
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    }))
    .unwrap();
    manifest.validate().unwrap();
    fs::write(&catalog, serde_json::to_vec_pretty(&manifest).unwrap()).unwrap();
    paths
}

#[test]
fn one_release_ignores_unrelated_drafts_but_checks_policy_and_identity() {
    let root = test_repo();
    let repo = root.path();
    let selected = add_agent_skill(repo, "selected");
    let unfinished = add_skill(repo, "unfinished");
    fs::remove_file(repo.join(unfinished.catalog)).unwrap();
    let check = || validate_selected(repo, std::slice::from_ref(&selected));
    check().unwrap();
    fs::write(repo.join("policy/allowed-publishers.txt"), "another").unwrap();
    assert!(check().unwrap_err().contains("not allowed"));
    fs::write(repo.join("policy/allowed-publishers.txt"), "marketplace").unwrap();
    let path = repo.join(&selected.source).join("plugin.json");
    let manifest = fs::read_to_string(&path).unwrap();
    fs::write(path, manifest.replace("selected", "other")).unwrap();
    assert!(check().unwrap_err().contains("identity"));
}

#[test]
fn scoped_validation_rejects_colliding_targets_and_reused_revocations() {
    let root = test_repo();
    let repo = root.path();
    let selected = add_agent_skill(repo, "review");
    let check = || validate_selected(repo, std::slice::from_ref(&selected));
    let other = repo.join("catalog/plugins/review/1.0.0.json");
    fs::create_dir_all(other.parent().unwrap()).unwrap();
    let mut manifest: serde_json::Value = serde_json::to_value(
        crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/plugin/package/plugin.json"),
        )
        .unwrap(),
    )
    .unwrap();
    manifest["id"] = serde_json::json!("marketplace/review");
    manifest["version"] = serde_json::json!("1.0.0");
    fs::write(&other, manifest.to_string()).unwrap();
    assert!(
        check()
            .unwrap_err()
            .contains("duplicated across package types")
    );
    fs::remove_file(other).unwrap();
    fs::write(
        repo.join("revocations/revocations.json"),
        serde_json::json!({
            "schemaVersion": 1, "revoked": [{
                "id": "marketplace/review", "version": "1.0.0",
                "digest": format!("sha256:{}", "0".repeat(64))
            }]
        })
        .to_string(),
    )
    .unwrap();
    assert!(check().unwrap_err().contains("revoked version"));
}

#[cfg(unix)]
#[test]
fn scoped_validation_rejects_symlink_parents_on_either_side() {
    for directory in ["src/skills", "catalog/skills/review"] {
        let root = test_repo();
        let repo = root.path();
        let selected = add_skill(repo, "review");
        fs::rename(repo.join(directory), repo.join("elsewhere")).unwrap();
        std::os::unix::fs::symlink(repo.join("elsewhere"), repo.join(directory)).unwrap();
        assert!(
            validate_selected(repo, &[selected])
                .unwrap_err()
                .contains("real directory")
        );
    }
}

fn add_agent_skill(repo: &Path, name: &str) -> ReleasePaths {
    let paths = ReleasePaths::from_selector(&format!("skills/{name}/1.0.0")).unwrap();
    let root = repo.join(&paths.source);
    fs::create_dir_all(root.join("skills/review")).unwrap();
    fs::write(root.join("skills/review/SKILL.md"), "# Review").unwrap();
    fs::write(root.join("README.md"), "Review").unwrap();
    fs::write(root.join("LICENSE"), "MIT").unwrap();
    fs::write(root.join("plugin.json"),serde_json::json!({
        "$schema":crate::agent::SCHEMA,"name":name,"displayName":"Review","version":"1.0.0","description":"Reviews changes.",
        "extensions":{(crate::agent::NAMESPACE):{"publisher":"marketplace","packageType":"skill","source":"thirdParty"}}
    }).to_string()).unwrap();
    paths
}

#[test]
fn changed_validation_combines_commits_index_worktree_and_untracked_files() {
    let root = test_repo();
    let repo = root.path();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "base"]);
    validate_changed(repo, "HEAD").unwrap();
    let check = || validate_changed(repo, "HEAD^");
    let committed = add_agent_skill(repo, "committed");
    fs::remove_file(repo.join(&committed.source).join("LICENSE")).unwrap();
    git(repo, &["add", "."]);
    git(repo, &["commit", "-m", "incomplete payload"]);
    let staged = add_agent_skill(repo, "staged");
    fs::remove_file(repo.join(&staged.source).join("LICENSE")).unwrap();
    git(repo, &["add", "."]);
    let untracked = add_agent_skill(repo, "untracked");
    fs::remove_file(repo.join(&untracked.source).join("LICENSE")).unwrap();
    let error = check().unwrap_err();
    assert!(error.contains("LICENSE"), "{error}");
    for release in [committed, staged, untracked] {
        assert!(error.contains(&release.source), "{error}");
        fs::write(repo.join(release.source).join("LICENSE"), "MIT").unwrap();
    }
    check().unwrap();
    let path = repo.join("src/skills/committed/1.0.0/plugin.json");
    let manifest = fs::read_to_string(&path).unwrap();
    fs::write(
        &path,
        manifest.replace("1.1.0/plugin.schema.json", "2.0.0/plugin.schema.json"),
    )
    .unwrap();
    assert!(check().unwrap_err().contains("$schema"));
    fs::write(path, manifest).unwrap();
    let orphan = add_agent_skill(repo, "orphan");
    fs::remove_file(repo.join(&orphan.source).join("plugin.json")).unwrap();
    assert!(check().unwrap_err().contains("orphan"));
    fs::remove_dir_all(repo.join(orphan.source)).unwrap();
    fs::write(
        repo.join("policy/allowed-publishers.txt"),
        "marketplace\nother",
    )
    .unwrap();
    // This minimal fixture intentionally has no templates. A policy edit must check them.
    assert!(check().unwrap_err().contains("templates"));
}

#[test]
fn selected_release_honors_reserved_publisher_and_developer_together() {
    let root = test_repo();
    let repo = root.path();
    let release = add_agent_skill(repo, "selected");
    fs::write(
        repo.join("policy/allowed-publishers.txt"),
        "studio=Studio\nmarketplace",
    )
    .unwrap();
    let path = repo.join(&release.source).join("plugin.json");
    let mut manifest: serde_json::Value =
        serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    manifest["author"]["name"] = serde_json::json!("Studio");
    manifest["extensions"][crate::agent::NAMESPACE]["overview"] =
        serde_json::json!("Ask for a review.");
    let check = |value: &serde_json::Value| {
        fs::write(&path, value.to_string()).unwrap();
        validate_selected(repo, std::slice::from_ref(&release))
    };
    assert!(check(&manifest).unwrap_err().contains("reserved publisher"));
    manifest["extensions"][crate::agent::NAMESPACE]["publisher"] = serde_json::json!("studio");
    // A distributor can also maintain a skill with third-party provenance.
    check(&manifest).unwrap();
    manifest["extensions"][crate::agent::NAMESPACE]["source"] = serde_json::json!("official");
    check(&manifest).unwrap();
    manifest["author"]["name"] = serde_json::json!("Other");
    assert!(check(&manifest).unwrap_err().contains("requires developer"));
}
