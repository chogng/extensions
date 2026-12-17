use std::fs;

use serde_json::json;
use tempfile::TempDir;
use zip::ZipArchive;

use super::load_package;
use super::verify_archive_bytes;
use super::write_deterministic_archive;
use crate::model::PackageManifest;

#[test]
fn flat_source_builds_a_standard_release_and_preserves_the_previous_zip_manifest() {
    use std::io::Read;

    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../src/plugins/crossref");
    let tmp = TempDir::new().unwrap();
    let archive = |version: &str| {
        let source = root.join(version);
        let manifest = crate::validate::read_manifest(&source.join("plugin.json")).unwrap();
        let snapshot = load_package(&source, &manifest).unwrap();
        let path = tmp.path().join(format!("{version}.zip"));
        write_deterministic_archive(&source, &path, manifest.updated_at.as_deref()).unwrap();
        verify_archive_bytes(&fs::read(&path).unwrap(), &snapshot).unwrap();
        let mut zip = ZipArchive::new(fs::File::open(&path).unwrap()).unwrap();
        let mut bytes = Vec::new();
        zip.by_name("plugin.json")
            .unwrap()
            .read_to_end(&mut bytes)
            .unwrap();
        let unpacked = tmp.path().join(version);
        zip.extract(&unpacked).unwrap();
        let standard = unpacked.join("plugin.json");
        assert_eq!(crate::validate::read_manifest(&standard).unwrap(), manifest);
        assert_eq!(
            load_package(&unpacked, &manifest).unwrap().digest,
            snapshot.digest
        );
        let config: serde_json::Value =
            serde_json::from_slice(&fs::read(unpacked.join("mcp.json")).unwrap()).unwrap();
        assert_eq!(
            config["$schema"],
            "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
        );
        assert_eq!(
            config["mcpServers"],
            json!({"crossref":{
                "type":"stdio", "command":"./server/crossref.py", "args":[]
            }})
        );
        bytes
    };

    assert_eq!(
        archive("0.1.0"),
        fs::read(root.join("0.1.0/plugin.json")).unwrap()
    );
    let source: serde_json::Value =
        serde_json::from_slice(&fs::read(root.join("0.1.1/plugin.json")).unwrap()).unwrap();
    assert!(!root.join("0.1.1/mcp.json").exists());
    assert_eq!(source["mcp_url"], serde_json::Value::Null);
    assert_eq!(source["mcp_command"], "./server/crossref.py");
    let output: serde_json::Value = serde_json::from_slice(&archive("0.1.1")).unwrap();
    let listing = &output["extensions"][crate::agent::NAMESPACE];
    assert_eq!(
        output["$schema"],
        "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    );
    assert_eq!(output["name"], source["id"]);
    assert_eq!(output["author"]["name"], source["author"]);
    assert_eq!(listing["publisher"], "ash");
    assert_eq!(listing["displayName"], source["name"]);
    assert_eq!(listing["uiTargets"], source["supported_windows"]);
    assert_eq!(output["description"], source["summary"]["en"]);
    assert_eq!(listing["translations"]["zh-CN"], source["summary"]["zh-CN"]);
    assert_eq!(listing["overview"], source["description"]);
    assert_eq!(listing["tools"], source["tools"]);
    assert_eq!(listing["api_url"], "https://api.crossref.org");
    assert_eq!(
        output["extensions"]["io.github.chogng.ash"]["permissions"],
        source["permissions"]
    );
}

#[test]
fn github_archive_uses_only_the_official_remote_server() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../src/plugins");
    let tmp = TempDir::new().unwrap();
    let (id, version) = ("github", "0.2.4");
    let source = root.join(id).join(version);
    let manifest = crate::validate::read_manifest(&source.join("plugin.json")).unwrap();
    let snapshot = load_package(&source, &manifest).unwrap();
    let path = tmp.path().join(format!("{id}.zip"));
    write_deterministic_archive(&source, &path, manifest.updated_at.as_deref()).unwrap();
    verify_archive_bytes(&fs::read(&path).unwrap(), &snapshot).unwrap();
    let unpacked = tmp.path().join(id);
    ZipArchive::new(fs::File::open(path).unwrap())
        .unwrap()
        .extract(&unpacked)
        .unwrap();
    let standard = crate::validate::read_manifest(&unpacked.join("plugin.json")).unwrap();
    assert_eq!(standard, manifest);
    assert_eq!(
        load_package(&unpacked, &standard).unwrap().digest,
        snapshot.digest
    );
    let read = |name: &str| {
        serde_json::from_slice::<serde_json::Value>(&fs::read(unpacked.join(name)).unwrap())
            .unwrap()
    };
    let plugin = read("plugin.json");
    let listing = &plugin["extensions"][crate::agent::NAMESPACE];
    let ash = &plugin["extensions"]["io.github.chogng.ash"];
    let servers = &read("mcp.json")["mcpServers"];
    assert_eq!(servers.as_object().unwrap().len(), 1);
    assert_eq!(
        servers[id],
        json!({"type":"streamable-http","url":"https://api.githubcopilot.com/mcp/"})
    );
    assert_eq!(listing["api_url"], "https://api.github.com");
    assert_eq!(listing["tools"], json!([]));
    assert!(listing.get("mcp_runtimes").is_none());
    assert!(!unpacked.join("server").exists());
    let connector = read("connectors/github.json");
    assert_eq!(connector["authentication"], "oauth");
    assert_eq!(connector["mcpServer"], id);
    assert_eq!(
        ash["credentialSlots"][0]["requiredFor"],
        json!(["connector:github", "mcp:github"])
    );
}

#[test]
fn plugin_guide_starts_with_the_complete_template_manifest() {
    let template = include_str!("../../../templates/plugin/package/plugin.json").trim();
    let guide = include_str!("../../../templates/plugin/README.md");
    let mut lines = guide.lines();
    assert!(lines.any(|line| line == "```json"));
    for expected in template.lines() {
        assert_eq!(lines.next(), Some(expected));
    }
    assert_eq!(lines.next(), Some("```"));
}

#[test]
fn inline_oauth_servers_have_independent_bindings_and_reject_duplicate_connectors() {
    let mut source = json!({
        "id":"example-integration", "type":"plugin", "name":"Example Integration",
        "version":"0.1.0", "summary":"Track tasks.", "description":"Read tasks.",
        "supported_windows":["ide"], "author":"Example"
    });
    source["servers"] = json!({
        "docs":{"auth":"oauth","mcp_url":"https://example.invalid/docs","tools":[]},
        "chat":{"auth":"oauth","mcp_url":"https://example.invalid/chat","tools":["read_chat"],
            "connector":{"id":"messages"}}
    });
    let compile = |source: &serde_json::Value| {
        crate::agent::compile_source(source.to_string().as_bytes(), None)
    };
    let compiled = compile(&source).unwrap().unwrap();
    let plugin: serde_json::Value = serde_json::from_slice(&compiled.plugin).unwrap();
    assert_eq!(compiled.connectors.len(), 2);
    let slots = &plugin["extensions"]["io.github.chogng.ash"]["credentialSlots"];
    assert_eq!(
        slots[0]["requiredFor"],
        json!(["connector:messages", "mcp:chat"])
    );
    assert_eq!(
        slots[1]["requiredFor"],
        json!(["connector:docs", "mcp:docs"])
    );
    source["servers"]["chat"]["connector"]["id"] = json!("docs");
    assert!(compile(&source).is_err());
}

#[test]
fn a_flat_source_cannot_choose_a_publisher_or_override_the_generated_fields() {
    let source: serde_json::Value = serde_json::from_str(include_str!(
        "../../../src/plugins/crossref/0.1.1/plugin.json"
    ))
    .unwrap();
    for (key, value) in [
        ("id", json!("unknown-owner")),
        ("mcp_url", json!("https://example.org/mcp")),
        ("mcp_command", json!(null)),
        ("auth", json!("oauth")),
        ("auth", json!("api-key")),
        (
            "servers",
            json!({"second":{"mcp_url":"https://example.org/mcp"}}),
        ),
        ("mcp_args", json!("--search")),
        ("publisher", json!("ash")),
        ("source", json!("official")),
        ("updated_at", json!("2026-01-01")),
        ("extensions", json!({})),
        ("author", json!({"name":"Ash"})),
        ("summary", json!({"zh-CN":"查找论文"})),
    ] {
        let mut changed = source.clone();
        changed[key] = value;
        assert!(
            crate::agent::compile_source(changed.to_string().as_bytes(), None).is_err(),
            "{key}"
        );
    }
}

#[test]
fn inline_mcp_resolves_one_transport_and_rejects_an_ambiguous_source() {
    let mut source: serde_json::Value = serde_json::from_str(include_str!(
        "../../../src/plugins/crossref/0.1.1/plugin.json"
    ))
    .unwrap();
    let root = TempDir::new().unwrap();
    let path = root.path().join("plugin.json");
    let read = |value: &serde_json::Value| {
        fs::write(&path, value.to_string()).unwrap();
        crate::validate::read_manifest(&path)
    };
    source["mcp_args"] = json!(["--public"]);
    read(&source).unwrap();
    assert!(
        matches!(crate::agent::definition(root.path(), "crossref").unwrap(),
        super::McpDefinition::Stdio {args, runtime:Some(_), ..} if args == ["--public"])
    );
    source["mcp_command"] = json!("./../outside");
    read(&source).unwrap();
    assert!(crate::agent::definition(root.path(), "crossref").is_err());

    source.as_object_mut().unwrap().remove("mcp_command");
    source["mcp_url"] = json!("https://example.org/mcp");
    assert!(read(&source).is_err());
    source.as_object_mut().unwrap().remove("mcp_args");
    assert!(read(&source).is_err());
    source.as_object_mut().unwrap().remove("mcp_runtimes");
    source.as_object_mut().unwrap().remove("icon");
    source.as_object_mut().unwrap().remove("permissions");
    for name in ["LICENSE", "README.md"] {
        fs::write(root.path().join(name), "sample").unwrap();
    }
    let manifest = read(&source).unwrap();
    let snapshot = load_package(root.path(), &manifest).unwrap();
    let preview = &snapshot.mcp_previews["crossref"];
    assert_eq!(preview.hosting, "crossref_hosted");
    assert_eq!(preview.mcp_url.as_deref(), Some("https://example.org/mcp"));
    for invalid in [
        json!(null),
        json!("http://example.org/mcp"),
        json!("https://token@example.org/mcp"),
    ] {
        let mut changed = source.clone();
        changed["mcp_url"] = invalid;
        assert!(read(&changed).is_err());
    }
    fs::write(root.path().join("mcp.json"), "{}").unwrap();
    assert!(read(&source).unwrap_err().contains("cannot be combined"));
}

#[cfg(any(unix, windows))]
#[test]
fn scanning_and_archiving_reject_hard_links() {
    let root = TempDir::new().unwrap();
    let source = root.path().join("source");
    fs::create_dir(&source).unwrap();
    let original = root.path().join("original");
    fs::write(&original, "content").unwrap();
    fs::hard_link(original, source.join("linked")).unwrap();

    assert!(matches!(
        super::scan_and_digest(&source, None),
        Err(error) if error.contains("independent regular file")
    ));
    let error =
        write_deterministic_archive(&source, &root.path().join("package.zip"), None).unwrap_err();
    assert!(error.contains("independent regular file"), "{error}");
}

#[cfg(any(unix, windows))]
#[test]
fn hashing_rejects_same_size_file_replacement_after_scan() {
    let root = TempDir::new().unwrap();
    let path = root.path().join("payload");
    fs::write(&path, "old").unwrap();
    let original = super::independent_file(&path, &fs::symlink_metadata(&path).unwrap())
        .unwrap()
        .unwrap();
    fs::rename(&path, root.path().join("original")).unwrap();
    fs::write(&path, "new").unwrap();

    let error = super::hash_file(
        &mut sha2::Sha256::default(),
        &path,
        &crate::model::PackagePath::new("payload").unwrap(),
        original,
    )
    .unwrap_err();
    assert!(error.contains("changed during validation"), "{error}");
}

#[test]
fn editor_assets_are_archived_unchanged_without_interpreting_host_owned_fields() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("editor/vendor")).unwrap();
    fs::write(root.path().join("README.md"), "Editor documentation").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT").unwrap();
    let extension_manifest = br#"{"name":"example-editor","publisher":"example","version":"1.0.0","vendorRuntime":{"opaque":42},"contributes":{"customEditors":[{"viewType":"example.editor"}]}}"#;
    fs::write(root.path().join("editor/package.json"), extension_manifest).unwrap();
    fs::write(
        root.path().join("editor/vendor/runtime.data"),
        b"host-owned declaration",
    )
    .unwrap();
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2, "packageType": "editor", "source": "thirdParty", "id": "example/editor",
        "version": "1.0.0", "displayName": "Example Editor", "description": "An editor extension.",
        "capabilities": [{ "kind": "asset", "id": "editor-resources", "path": "editor" }]
    }))
    .unwrap();
    manifest.validate().unwrap();
    let package = load_package(root.path(), &manifest).unwrap();
    assert!(package.consumer_metadata.is_empty());
    let archive_root = TempDir::new().unwrap();
    let archive_path = archive_root.path().join("editor.zip");
    write_deterministic_archive(root.path(), &archive_path, None).unwrap();
    let archive_bytes = fs::read(&archive_path).unwrap();
    verify_archive_bytes(&archive_bytes, &package).unwrap();
    let mut archive = ZipArchive::new(std::io::Cursor::new(archive_bytes)).unwrap();
    let mut archived_manifest = Vec::new();
    std::io::Read::read_to_end(
        &mut archive.by_name("editor/package.json").unwrap(),
        &mut archived_manifest,
    )
    .unwrap();
    assert_eq!(archived_manifest, extension_manifest);

    fs::create_dir_all(root.path().join(".marketplace/consumers")).unwrap();
    fs::write(root.path().join(".marketplace/consumers/host.json"), b"{}").unwrap();
    assert!(
        load_package(root.path(), &manifest)
            .unwrap_err()
            .contains("legacy")
    );
}

#[test]
fn generic_package_does_not_require_consumer_metadata() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("skill")).unwrap();
    fs::write(root.path().join("README.md"), "# Review\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("skill/SKILL.md"),
        "---\nname: review\ndescription: Reviews changes.\n---\n\n# Review\n",
    )
    .unwrap();
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "license": "MIT",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    }))
    .unwrap();
    manifest.validate().unwrap();

    let package = load_package(root.path(), &manifest).unwrap();

    assert_eq!(package.stats.file_count, 3);
    assert!(package.consumer_metadata.is_empty());
    assert!(package.digest.to_string().starts_with("sha256:"));
}

#[test]
fn skill_contents_are_owned_by_the_consumer() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("skill")).unwrap();
    fs::write(root.path().join("README.md"), "# Review\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("skill/SKILL.md"),
        "# Review\n\nUse the host's supported Skill format.\n",
    )
    .unwrap();
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    }))
    .unwrap();

    manifest.validate().unwrap();
    load_package(root.path(), &manifest).unwrap();
}

#[test]
fn declared_consumer_metadata_is_collected_without_product_parsing() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("skill")).unwrap();
    fs::create_dir_all(root.path().join(".marketplace/consumers")).unwrap();
    fs::write(root.path().join("README.md"), "# Review\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("skill/SKILL.md"),
        "---\nname: review\ndescription: Reviews changes.\n---\n\n# Review\n",
    )
    .unwrap();
    fs::write(
        root.path().join(".marketplace/consumers/some-host.json"),
        r#"{"arbitraryProductField":true}"#,
    )
    .unwrap();
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "license": "MIT",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}],
        "consumers": {"some-host": {"metadataPath": ".marketplace/consumers/some-host.json"}}
    }))
    .unwrap();
    manifest.validate().unwrap();

    let package = load_package(root.path(), &manifest).unwrap();

    assert_eq!(
        package.consumer_metadata["some-host"]["arbitraryProductField"],
        true
    );
}

#[test]
fn bundled_mcp_requires_verified_archives_for_every_declared_target() {
    use sha2::Digest;
    use sha2::Sha256;

    let root = TempDir::new().unwrap();
    let dir = root.path();
    fs::create_dir(dir.join("mcp")).unwrap();
    fs::create_dir(dir.join("server")).unwrap();
    fs::create_dir(dir.join("mcp-dependencies")).unwrap();
    let server = dir.join("server/sample.py");
    fs::write(&server, "#!/usr/bin/env python3\n").unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&server, fs::Permissions::from_mode(0o755)).unwrap();
    }
    let manifest = crate::model::PackagePath::new("mcp/package.json").unwrap();
    let validate = || {
        let package = super::scan_and_digest(dir, None)?;
        super::validate_mcp_manifest(
            dir,
            &manifest,
            "example",
            &package.entries,
            &mut Default::default(),
        )
    };
    let artifact = |target, platform| {
        json!({
            "target":target,
            "sha256":format!("{:x}", Sha256::digest(platform)),
            "wheel":format!("aa/bb/{}/sample-1.0.0-cp313-cp313-{platform}.whl", "1".repeat(60))
        })
    };
    let artifacts = [
        artifact("x86_64-pc-windows-msvc", "win_amd64"),
        artifact("aarch64-pc-windows-msvc", "win_arm64"),
    ];
    let write_definition = |source| {
        let definition = json!({
            "schemaVersion":1,"transport":"stdio","command":"server/sample.py",
            "runtime":{"type":"python","version":"~3.13.0","dependencySource":source,
                "dependencies":[{"name":"sample","version":"1.0.0","artifacts":artifacts}]}
        });
        fs::write(dir.join(manifest.as_str()), definition.to_string()).unwrap();
    };
    write_definition("registry");
    let downloads = validate().unwrap();
    let [options] = downloads.as_slice() else {
        panic!("expected one download group for the sample dependency");
    };
    assert_eq!(options.len(), artifacts.len());
    for artifact in &artifacts {
        let expected = json!({"target": artifact["target"], "sha256": artifact["sha256"]});
        assert!(options.iter().any(|option| json!(option) == expected));
    }
    write_definition("unknown");
    assert!(validate().is_err());
    write_definition("bundled");
    let path = |index: usize| {
        dir.join(format!(
            "mcp-dependencies/{}.whl",
            artifacts[index]["sha256"].as_str().unwrap()
        ))
    };
    fs::write(path(0), "win_amd64").unwrap();
    assert!(validate().unwrap_err().contains("does not exist"));
    fs::write(path(1), "modified").unwrap();
    assert!(validate().unwrap_err().contains("SHA-256 mismatch"));
    fs::write(path(1), "win_arm64").unwrap();
    assert!(validate().unwrap().is_empty());
}

#[test]
fn remote_mcp_package_validates_without_a_local_server() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("mcp")).unwrap();
    fs::write(root.path().join("README.md"), "# Example MCP\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("mcp/package.json"),
        r#"{"schemaVersion":1,"transport":"http","url":"https://example.invalid/mcp"}"#,
    )
    .unwrap();
    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "mcp",
        "source": "thirdParty",
        "id": "community/example-mcp",
        "version": "1.0.0",
        "displayName": "Example MCP",
        "description": "A remote MCP integration.",
        "license": "MIT",
        "capabilities": [{"kind": "mcp", "id": "example-mcp", "path": "mcp/package.json"}]
    }))
    .unwrap();

    manifest.validate().unwrap();
    load_package(root.path(), &manifest).unwrap();
}

#[test]
fn asset_manifests_require_objects_even_if_a_struct_would_accept_an_array() {
    let root = TempDir::new().unwrap();
    let path = root.path().join("package.json");
    fs::write(&path, "  [1, []]").unwrap();
    let error = super::read_json_object::<super::ThemePackageManifest>(&path, "theme")
        .err()
        .expect("a positional array must not pass as a theme");
    assert!(error.contains("JSON object"));
    fs::write(&path, r#" {"schemaVersion": 1, "themes": []}"#).unwrap();
    super::read_json_object::<super::ThemePackageManifest>(&path, "theme").unwrap();
}

#[test]
fn theme_requires_a_theme_asset_package() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("theme/themes")).unwrap();
    fs::write(root.path().join("README.md"), "# Example Theme\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("theme/package.json"),
        r#"{
            "schemaVersion": 1,
            "themes": [{
                "id": "example-dark",
                "displayName": "Example Dark",
                "appearance": "dark",
                "path": "themes/example-dark.json"
            }]
        }"#,
    )
    .unwrap();
    fs::write(
        root.path().join("theme/themes/example-dark.json"),
        r##"{"colors":{"background":"#111111","foreground":"#eeeeee"}}"##,
    )
    .unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "theme",
        "source": "thirdParty",
        "id": "community/example-theme",
        "version": "1.0.0",
        "displayName": "Example Theme",
        "description": "A static color theme.",
        "license": "MIT",
        "capabilities": [{
            "kind": "asset",
            "id": "theme-assets",
            "path": "theme"
        }]
    }))
    .unwrap();

    manifest.validate().unwrap();
    load_package(root.path(), &manifest).unwrap();
}

#[test]
fn localization_catalog_requires_declared_metadata() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("localization")).unwrap();
    fs::write(root.path().join("README.md"), "# Example Localization\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("localization/package.json"),
        serde_json::to_vec(&json!({
            "schemaVersion": 1,
            "locale": "fr",
            "languageName": "French",
            "localizedLanguageName": "Français",
            "catalogVersion": "example-1",
            "bundles": {"example": {"hello": "Bonjour"}}
        }))
        .unwrap(),
    )
    .unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "localization",
        "source": "thirdParty",
        "id": "community/example-localization",
        "version": "1.0.0",
        "displayName": "Example Localization",
        "description": "A static locale catalog.",
        "localizations": [{
            "locale": "fr",
            "languageName": "French",
            "localizedLanguageName": "Français"
        }],
        "capabilities": [{"kind": "asset", "id": "localization-catalog", "path": "localization"}]
    }))
    .unwrap();

    manifest.validate().unwrap();
    load_package(root.path(), &manifest).unwrap();

    fs::write(
        root.path().join("localization/package.json"),
        serde_json::to_vec(&json!({
            "schemaVersion": 1,
            "locale": "fr",
            "languageName": "French",
            "localizedLanguageName": "Français (Canada)",
            "catalogVersion": "example-1",
            "bundles": {"example": {"hello": "Bonjour"}}
        }))
        .unwrap(),
    )
    .unwrap();
    let error = load_package(root.path(), &manifest).unwrap_err();
    assert!(
        error.contains("metadata does not match catalog declaration"),
        "{error}"
    );
}

#[test]
fn language_pairs_language_assets_with_consumer_launch_metadata() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("language")).unwrap();
    fs::create_dir_all(root.path().join("server/example-language")).unwrap();
    fs::create_dir_all(root.path().join(".marketplace/consumers")).unwrap();
    fs::write(root.path().join("README.md"), "# Example LSP\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("language/package.json"),
        r#"{"name":"example-language","contributes":{"languages":[{"id":"example"}]}}"#,
    )
    .unwrap();
    let server = root.path().join("server/example-language/server");
    fs::write(&server, "#!/bin/sh\nexit 0\n").unwrap();
    fs::write(
        root.path().join(".marketplace/consumers/example-host.json"),
        r#"{"transport":"stdio","command":"server/example-language/server","languages":["example"]}"#,
    )
    .unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;

        fs::set_permissions(&server, fs::Permissions::from_mode(0o755)).unwrap();
    }

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/example-lsp",
        "version": "1.0.0",
        "displayName": "Example LSP",
        "description": "A Language package with an LSP server.",
        "license": "MIT",
        "languages": [{
            "id": "example",
            "displayName": "Example",
            "fileExtensions": [".example"],
            "lsp": true
        }],
        "capabilities": [
            {
                "kind": "asset",
                "id": "language-assets",
                "path": "language"
            },
            {
                "kind": "executable",
                "id": "example-language-server",
                "path": "server/example-language/server"
            }
        ],
        "consumers": {
            "example-host": {
                "compatibility": ">=2.0.0",
                "metadataPath": ".marketplace/consumers/example-host.json"
            }
        }
    }))
    .unwrap();

    manifest.validate().unwrap();
    let package = load_package(root.path(), &manifest).unwrap();

    assert_eq!(
        package.consumer_metadata["example-host"]["transport"],
        "stdio"
    );
    assert_eq!(
        package.consumer_metadata["example-host"]["languages"][0],
        "example"
    );
}

#[test]
fn schema_two_language_assets_must_match_catalog_discovery_metadata() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("language")).unwrap();
    fs::write(root.path().join("README.md"), "# Example Language\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("language/package.json"),
        r#"{
            "contributes": {
                "languages": [{"id": "example", "extensions": [".different"]}]
            }
        }"#,
    )
    .unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/example-language",
        "version": "2.0.0",
        "displayName": "Example Language",
        "description": "Example language support.",
        "languages": [{
            "id": "example",
            "displayName": "Example",
            "fileExtensions": [".example"]
        }],
        "capabilities": [{
            "kind": "asset",
            "id": "language-assets",
            "path": "language"
        }]
    }))
    .unwrap();
    manifest.validate().unwrap();

    let error = load_package(root.path(), &manifest).unwrap_err();
    assert!(error.contains("must match catalog languages"));
}

#[test]
fn schema_two_language_assets_require_referenced_editor_files() {
    let cases = [
        (
            json!({
                "languages": [{
                    "id": "example",
                    "extensions": [".example"],
                    "configuration": "./language-configuration.json"
                }]
            }),
            "language configuration path",
        ),
        (
            json!({
                "languages": [{"id": "example", "extensions": [".example"]}],
                "grammars": [{
                    "language": "example",
                    "scopeName": "source.example",
                    "path": "./syntaxes/example.tmLanguage.json"
                }]
            }),
            "language grammar path",
        ),
        (
            json!({
                "languages": [{"id": "example", "extensions": [".example"]}],
                "snippets": [{
                    "language": "example",
                    "path": "./snippets/example.json"
                }]
            }),
            "language snippet path",
        ),
    ];

    for (contributes, expected_error) in cases {
        let root = TempDir::new().unwrap();
        fs::create_dir_all(root.path().join("language")).unwrap();
        fs::write(root.path().join("README.md"), "# Example Language\n").unwrap();
        fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
        fs::write(
            root.path().join("language/package.json"),
            serde_json::to_vec(&json!({"contributes": contributes})).unwrap(),
        )
        .unwrap();

        let manifest: PackageManifest = serde_json::from_value(json!({
            "schemaVersion": 2,
            "packageType": "language",
            "source": "thirdParty",
            "id": "community/example-language",
            "version": "2.0.0",
            "displayName": "Example Language",
            "description": "Example language support.",
            "languages": [{
                "id": "example",
                "displayName": "Example",
                "fileExtensions": [".example"]
            }],
            "capabilities": [{
                "kind": "asset",
                "id": "language-assets",
                "path": "language"
            }]
        }))
        .unwrap();
        manifest.validate().unwrap();

        let error = load_package(root.path(), &manifest).unwrap_err();
        assert!(error.contains(expected_error), "{error}");
        assert!(error.contains("does not exist"), "{error}");
    }
}

#[test]
fn schema_two_language_assets_reject_undeclared_contribution_language_ids() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("language/syntaxes")).unwrap();
    fs::write(root.path().join("README.md"), "# Example Language\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(
        root.path().join("language/package.json"),
        r#"{
            "contributes": {
                "languages": [{"id": "example", "extensions": [".example"]}],
                "grammars": [{
                    "language": "different",
                    "scopeName": "source.example",
                    "path": "./syntaxes/example.tmLanguage.json"
                }]
            }
        }"#,
    )
    .unwrap();
    fs::write(
        root.path()
            .join("language/syntaxes/example.tmLanguage.json"),
        "{}",
    )
    .unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/example-language",
        "version": "2.0.0",
        "displayName": "Example Language",
        "description": "Example language support.",
        "languages": [{
            "id": "example",
            "displayName": "Example",
            "fileExtensions": [".example"]
        }],
        "capabilities": [{
            "kind": "asset",
            "id": "language-assets",
            "path": "language"
        }]
    }))
    .unwrap();
    manifest.validate().unwrap();

    let error = load_package(root.path(), &manifest).unwrap_err();
    assert!(error.contains("references undeclared language 'different'"));
}

#[cfg(unix)]
#[test]
fn executable_capability_requires_executable_mode() {
    let root = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("language")).unwrap();
    fs::create_dir_all(root.path().join("server")).unwrap();
    fs::write(root.path().join("README.md"), "# Example LSP\n").unwrap();
    fs::write(root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(root.path().join("language/package.json"), "{}").unwrap();
    fs::write(root.path().join("server/language-server"), "server\n").unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 1,
        "packageType": "language",
        "source": "thirdParty",
        "id": "community/example-lsp",
        "version": "1.0.0",
        "displayName": "Example LSP",
        "description": "A language package with an LSP server.",
        "license": "MIT",
        "languages": [{
            "id": "example",
            "displayName": "Example",
            "fileExtensions": [".example"],
            "lsp": true
        }],
        "capabilities": [
            {"kind": "asset", "id": "language-assets", "path": "language"},
            {
                "kind": "executable",
                "id": "example-language-server",
                "path": "server/language-server"
            }
        ]
    }))
    .unwrap();

    let error = load_package(root.path(), &manifest).unwrap_err();
    assert!(error.contains("must have an executable mode"));
}

#[cfg(unix)]
#[test]
fn deterministic_archive_preserves_executable_server_mode() {
    use std::os::unix::fs::PermissionsExt;

    let root = TempDir::new().unwrap();
    let server = root.path().join("server");
    fs::write(&server, "#!/bin/sh\nexit 0\n").unwrap();
    fs::set_permissions(&server, fs::Permissions::from_mode(0o755)).unwrap();
    let archive = root.path().join("package.zip");

    write_deterministic_archive(root.path(), &archive, None).unwrap();

    let mut zip = ZipArchive::new(fs::File::open(archive).unwrap()).unwrap();
    let entry = zip.by_name("server").unwrap();
    assert_eq!(entry.unix_mode().unwrap() & 0o111, 0o111);
}

#[test]
fn archive_verification_rejects_bytes_from_a_different_package() {
    let expected_root = TempDir::new().unwrap();
    fs::create_dir_all(expected_root.path().join("skill")).unwrap();
    fs::write(expected_root.path().join("README.md"), "# Expected\n").unwrap();
    fs::write(expected_root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(expected_root.path().join("skill/SKILL.md"), "# Review\n").unwrap();

    let other_root = TempDir::new().unwrap();
    fs::create_dir_all(other_root.path().join("skill")).unwrap();
    fs::write(other_root.path().join("README.md"), "# Different\n").unwrap();
    fs::write(other_root.path().join("LICENSE"), "MIT\n").unwrap();
    fs::write(other_root.path().join("skill/SKILL.md"), "# Review\n").unwrap();

    let manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2,
        "packageType": "skill",
        "source": "thirdParty",
        "id": "community/review",
        "version": "1.0.0",
        "displayName": "Review",
        "description": "Reviews changes.",
        "capabilities": [{"kind": "skill", "id": "review", "path": "skill"}]
    }))
    .unwrap();
    manifest.validate().unwrap();
    let snapshot = load_package(expected_root.path(), &manifest).unwrap();

    let archive_root = TempDir::new().unwrap();
    let archive_path = archive_root.path().join("package.zip");
    write_deterministic_archive(other_root.path(), &archive_path, None).unwrap();
    let bytes = fs::read(archive_path).unwrap();

    let error = verify_archive_bytes(&bytes, &snapshot).unwrap_err();
    assert!(error.contains("digest"), "{error}");
}

#[test]
fn declared_skill_icon_must_be_present_and_is_extracted_from_the_verified_zip() {
    let root = TempDir::new().unwrap();
    let targets = TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("skill/assets")).unwrap();
    for path in ["README.md", "LICENSE", "skill/SKILL.md"] {
        fs::write(root.path().join(path), "sample").unwrap();
    }
    let mut manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion": 2, "packageType": "skill", "source": "thirdParty",
        "id": "example/sample", "version": "1.0.0", "displayName": "Sample",
        "description": "Sample skill", "icon": "skill/assets/logo.svg",
        "capabilities": [{"kind":"skill","id":"sample","path":"skill"}]
    }))
    .unwrap();
    manifest.validate().unwrap();
    assert!(load_package(root.path(), &manifest).is_err());
    let path = root.path().join("skill/assets/logo.svg");
    fs::write(&path, "not an SVG").unwrap();
    assert!(load_package(root.path(), &manifest).is_err());
    let image = include_bytes!("../../../templates/plugin/package/assets/icon.svg");
    fs::write(path, image).unwrap();
    let submission = super::Submission {
        root: root.path().to_owned(),
        revoked: false,
        unlisted: false,
        recommendation_rank: None,
        snapshot: load_package(root.path(), &manifest).unwrap(),
        manifest: manifest.clone(),
    };
    super::write_package(&submission, targets.path()).unwrap();
    assert_eq!(
        fs::read(
            targets
                .path()
                .join("packages/example/sample/1.0.0/icon.svg")
        )
        .unwrap(),
        image
    );
    for path in ["https://example.org/x.svg", "icon.png", "icon//logo.svg"] {
        manifest.icon = Some(super::PackagePath::new(path).unwrap());
        assert!(manifest.validate().is_err());
    }
}

#[test]
fn plugin_validates_every_asset_alongside_other_capabilities() {
    let root = TempDir::new().unwrap();
    for file in [
        "README.md",
        "LICENSE",
        "connector.json",
        "editor/package.json",
        "theme/themes/night.json",
    ] {
        let path = root.path().join(file);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, "{}").unwrap();
    }
    fs::write(root.path().join("theme/package.json"), r#"{"schemaVersion":1,"themes":[{"id":"night","displayName":"Night","appearance":"dark","path":"themes/night.json"}]}"#).unwrap();
    let mut manifest: PackageManifest = serde_json::from_value(json!({
        "schemaVersion":2, "packageType":"plugin", "source":"thirdParty", "id":"example/mixed",
        "version":"1.0.0", "displayName":"Mixed", "description":"Editor and theme.",
        "capabilities":[
            {"id":"integration","kind":"connector","path":"connector.json"},
            {"id":"keys","kind":"asset","path":"editor"},
            {"id":"night","kind":"asset","path":"theme"}
        ]
    }))
    .unwrap();
    manifest.validate().unwrap();
    load_package(root.path(), &manifest).unwrap();
    fs::remove_file(root.path().join("theme/themes/night.json")).unwrap();
    assert!(load_package(root.path(), &manifest).is_err());
    for path in [
        "unknown",
        "theme/themes",
        "language",
        "localization",
        "editor",
    ] {
        manifest.capabilities[2].path = crate::model::PackagePath::new(path).unwrap();
        assert!(manifest.validate().is_err(), "{path}");
    }
}

#[test]
fn aggregate_plugins_keep_local_commands_separate_from_oauth() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../src/plugins");
    let tmp = TempDir::new().unwrap();
    for (id, version) in [("github", "0.3.0"), ("openalex", "0.2.0")] {
        let source = root.join(id).join(version);
        let manifest = crate::validate::read_manifest(&source.join("plugin.json")).unwrap();
        let snapshot = load_package(&source, &manifest).unwrap();
        let path = tmp.path().join(format!("{id}-{version}.zip"));
        write_deterministic_archive(&source, &path, manifest.updated_at.as_deref()).unwrap();
        verify_archive_bytes(&fs::read(&path).unwrap(), &snapshot).unwrap();
        let unpacked = tmp.path().join(id);
        ZipArchive::new(fs::File::open(&path).unwrap())
            .unwrap()
            .extract(&unpacked)
            .unwrap();
        for file in ["plugin.json", "mcp.json"] {
            assert_eq!(
                fs::read(source.join(file)).unwrap(),
                fs::read(unpacked.join(file)).unwrap()
            );
        }
        let reloaded = load_package(&unpacked, &manifest).unwrap();
        assert_eq!(reloaded.digest, snapshot.digest);
        assert_eq!(reloaded.mcp_previews, snapshot.mcp_previews);
        assert!(snapshot.mcp_previews[id].connectors.contains_key(id));
        let read = |name: &str| {
            serde_json::from_slice::<serde_json::Value>(&fs::read(unpacked.join(name)).unwrap())
                .unwrap()
        };
        let plugin = read("plugin.json");
        let ash = &plugin["extensions"]["io.github.chogng.ash"];
        assert_eq!(plugin["$schema"], crate::agent::SCHEMA);
        assert_eq!(plugin["displayName"], manifest.display_name);
        assert!(ash.get("displayName").is_none());
        assert_eq!(read("mcp.json")["$schema"], crate::agent::MCP_SCHEMA);
        assert_eq!(ash["supported_windows"], json!(["ide", "agents"]));
        assert!(ash.get("uiTargets").is_none());
        let settings = &ash["servers"];
        let servers = &read("mcp.json")["mcpServers"];
        assert_eq!(plugin["extensions"].as_object().unwrap().len(), 1);
        assert!(ash.get("icon").is_none());
        assert_eq!(manifest.icon.as_ref().unwrap().as_str(), "assets/icon.svg");
        assert!(ash.get("contributions").is_none());
        assert!(ash.get("credentialSlots").is_none());
        assert!(!unpacked.join("connectors").exists());
        assert_eq!(settings[id]["auth"], "oauth");
        assert!(settings[id].get("url").is_none());
        assert_eq!(servers[id]["type"], "streamable-http");
        if id == "github" {
            assert_eq!(servers.as_object().unwrap().len(), 1);
            assert_eq!(settings.as_object().unwrap().len(), 1);
            assert!(!unpacked.join("server").exists());
            assert!(!plugin.to_string().contains("github-checks"));
        } else {
            let local = "openalex-public";
            assert_eq!(
                servers[local],
                json!({"type":"stdio","command":"./server/openalex.py","args":[]})
            );
            assert_eq!(
                settings[local]["runtime"],
                json!({"type":"python","version":"~3.13.0","dependencies":[]})
            );
            assert_eq!(settings[local]["url"], "https://api.openalex.org");
            assert_eq!(
                settings[local]["tools"],
                json!(snapshot.mcp_previews[local].tools)
            );
        }
    }
}

#[test]
fn unified_servers_reject_ambiguous_addresses_and_product_account_substitution() {
    let source = br#"{
        "id":"github","name":"GitHub","type":"plugin","version":"0.3.0",
        "summary":"Read issues.","description":"Review PRs.","supported_windows":["ide"],
        "servers":{
            "github-api":{"name":"GitHub API","url":"https://api.github.com","urlType":"api","auth":"github"},
            "github":{"name":"GitHub MCP","url":"https://api.githubcopilot.com/mcp/","urlType":"mcp","auth":"oauth"}
        }
    }"#;
    for (id, field, value) in [
        ("github-api", "url", json!("https://other.example.org")),
        ("github-api", "command", json!("./server/test.mjs")),
        ("github", "mcp_url", json!("https://example.org/mcp")),
        ("github", "urlType", json!("other")),
        ("github", "url", json!("https://example.org/mcp?secret=x")),
        ("github", "command", json!("./server/test.mjs")),
        ("github", "runtime", json!({"type":"node","version":">=20"})),
        ("github", "mcp_args", json!([])),
    ] {
        let mut input: serde_json::Value = serde_json::from_slice(source).unwrap();
        input["servers"][id][field] = value;
        assert!(
            crate::agent::compile_source(input.to_string().as_bytes(), None).is_err(),
            "{id} {field}"
        );
    }
    assert!(
        crate::agent::compile_with_owners(
            source,
            None,
            r#"{"github":{"publisher":"someone","source":"thirdParty"}}"#
        )
        .is_err()
    );
}

#[test]
fn compact_servers_share_one_manifest_and_reject_duplicate_connector_ids() {
    let mut plugin = json!({
        "id":"openalex","name":"OpenAlex","type":"plugin","version":"0.2.0",
        "summary":"Find papers.","description":"Review papers.","supported_windows":["ide"],
        "servers":{"openalex":{"name":"OpenAlex MCP","url":"https://mcp.openalex.org/mcp","urlType":"mcp","auth":"oauth"}}
    });
    plugin["servers"]["team"] = json!({
        "url": "https://example.org/mcp", "urlType":"mcp", "auth":"oauth", "connector":{"id":"research"}
    });
    let compile =
        |p: &serde_json::Value| crate::agent::compile_source(p.to_string().as_bytes(), None);
    let compiled = compile(&plugin).unwrap().unwrap();
    assert!(compiled.connectors.is_empty());
    assert_eq!(
        compiled.listing.unwrap()["capabilities"],
        json!([
            {"id":"openalex", "path":"plugin.json", "kind":"connector"},
            {"id":"research", "path":"plugin.json", "kind":"connector"}
        ])
    );
    plugin["servers"]["team"]["connector"]["id"] = json!("openalex");
    assert!(compile(&plugin).is_err());
}

#[test]
fn standard_plugin_checks_ownership_windows_and_transport_bindings() {
    let root =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../src/plugins/github/0.3.0");
    let raw = fs::read(root.join("plugin.json")).unwrap();
    assert!(crate::agent::compile_source(&raw, None).unwrap().is_none());
    for (key, value) in [
        ("id", json!("other/github")),
        ("uiTargets", json!(["ide"])),
        ("supported_windows", json!(null)),
        ("servers", json!({"other":{"name":"Unknown"}})),
        (
            "servers",
            json!({"github":{"name":"GitHub","command":"./server/run"}}),
        ),
        (
            "servers",
            json!({"github":{"name":"GitHub","auth":"github"}}),
        ),
    ] {
        let mut plugin: serde_json::Value = serde_json::from_slice(&raw).unwrap();
        plugin["extensions"]["io.github.chogng.ash"][key] = value;
        assert!(
            crate::agent::parse(&root, plugin.to_string().as_bytes(), || Ok(
                "2026-12-17".into()
            ))
            .is_err(),
            "{key}"
        );
    }
}
