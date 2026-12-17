use std::collections::BTreeMap;
use std::path::Path;

use serde_json::Value;
use serde_json::json;

use super::validate_repository;
use crate::model::PackageManifest;
use crate::model::PackageSource;

#[test]
fn canonical_repository_passes_without_linking_a_consumer() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let repository = validate_repository(&root).unwrap();
    let submissions = repository.submissions;
    let mut ranked: Vec<_> = submissions
        .iter()
        .filter_map(|entry| {
            entry.recommendation_rank.inspect(|&rank| {
                assert_eq!(
                    entry.signed_metadata()["marketplaceListing"]["recommendationRank"],
                    rank
                );
            })
        })
        .collect();
    ranked.sort_unstable();
    assert_eq!(ranked, (1..=ranked.len() as u32).collect::<Vec<_>>());
    assert!(
        super::apply_recommendations("ash/example\nash/example", &mut [])
            .unwrap_err()
            .contains("duplicate")
    );
    assert!(super::apply_recommendations("ash/missing", &mut []).is_err());
    let catalog = crate::homepage::catalog_data_bytes(&submissions);
    let cards: Vec<Value> = serde_json::from_slice(&catalog).unwrap();

    assert!(
        cards
            .iter()
            .all(|card| matches!(card["packageType"].as_str(), Some("plugin" | "skill")))
    );
    for (name, category) in [
        ("aurora-theme", "theme"),
        ("css", "language"),
        ("ash-language-fr", "localization"),
        ("keymap-sublime", "editor"),
    ] {
        let card = cards
            .iter()
            .find(|c| c["id"] == format!("ash/{name}"))
            .unwrap();
        assert_eq!(card["packageType"], "plugin");
        assert_eq!(card["assetTypes"], json!([category]));
        assert!(card["searchText"].as_str().unwrap().contains(category));
    }
    for (old, new) in [
        (
            "marketplace/chrome-devtools-mcp",
            "marketplace/chrome-devtools",
        ),
        (
            "marketplace/playwright-mcp",
            "marketplace/playwright-browser",
        ),
    ] {
        assert!(!cards.iter().any(|card| card["id"] == old));
        let card = cards.iter().find(|card| card["id"] == new).unwrap();
        assert_eq!(card["packageType"], "plugin");
        assert_eq!(card["capabilitySummary"], "mcp");
    }

    let cli = submissions
        .iter()
        .find(|s| {
            s.manifest.id.to_string() == "ash/playwright-cli"
                && s.manifest.version.to_string() == "0.1.26"
        })
        .unwrap();
    let signed = cli.signed_metadata();
    assert_eq!(signed["marketplaceCli"], json!(["playwright-cli"]));
    let caps = &signed["marketplaceCatalog"]["manifest"]["capabilities"];
    assert_eq!(caps[0]["kind"], "executable");
    assert_eq!(caps[0]["runtime"], "node");
    assert_eq!(caps[1]["kind"], "skill");
    assert!(
        cards
            .iter()
            .any(|c| c["id"] == "ash/playwright-cli" && c["packageType"] == "plugin")
    );
    for retired in ["ash/playwright", "ash/playwright-interactive"] {
        assert!(!cards.iter().any(|c| c["id"] == retired));
    }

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
fn ash_packages_have_one_discoverable_identity_and_retain_historical_targets() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let releases = validate_repository(&root).unwrap().submissions;
    for (id, version, count) in [
        ("ash/docs", "0.10.1", 3),
        ("ash/sheets", "0.5.1", 2),
        ("ash/slides", "0.5.1", 5),
    ] {
        let package = releases
            .iter()
            .find(|s| s.manifest.id.to_string() == id && s.manifest.version.to_string() == version)
            .unwrap();
        let signed = package.signed_metadata();
        let downloads = signed["marketplaceMcpDownloads"].as_array().unwrap();
        assert_eq!(downloads.len(), count);
        for options in downloads {
            for file in options.as_array().unwrap() {
                assert!(file["sizeBytes"].as_u64().is_some_and(|n| n > 0));
                assert_eq!(file["sha256"].as_str().unwrap().len(), 64);
                assert!(file.get("wheel").is_none());
            }
        }
    }
    for release in releases.iter().filter(|s| !s.revoked && !s.unlisted) {
        let manifest = &release.manifest;
        if manifest.source == PackageSource::Official {
            assert_eq!(manifest.id.publisher(), "ash", "{}", manifest.id);
            assert_eq!(
                release.signed_metadata()["marketplaceListing"]["developer"],
                "Ash"
            );
        }
    }
    for release in releases.iter().filter(|s| s.unlisted && !s.revoked) {
        assert_eq!(release.signed_metadata()["marketplaceUnlisted"], true);
        let name = release.manifest.id.name();
        let current = if name == "playwright" {
            "ash/playwright-cli".to_owned()
        } else {
            format!("ash/{name}")
        };
        assert!(releases.iter().any(|s| s.manifest.id.to_string() == current
            && !s.revoked
            && !s.unlisted
            && s.signed_metadata()["marketplaceListing"]["developer"] == "Ash"));
    }
}

#[test]
fn agent_plugins_discover_fixed_components_and_reject_duplicate_declarations() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    let path = root.join("plugin.json");
    let mut plugin = json!({
        "$schema":crate::agent::SCHEMA, "name":"sample","version":"1.2.3",
        "description":"A sample plugin.", "displayName":"Sample", "license":"MIT",
        "extensions":{(crate::agent::NAMESPACE):{
            "publisher":"marketplace","packageType":"plugin","source":"thirdParty"
        }}
    });
    std::fs::write(&path, plugin.to_string()).unwrap();
    for file in ["README.md", "LICENSE"] {
        std::fs::write(root.join(file), "Sample").unwrap();
    }
    std::fs::create_dir_all(root.join("skills/sample")).unwrap();
    std::fs::write(root.join("skills/sample/SKILL.md"), "Sample").unwrap();
    std::fs::write(
        root.join("mcp.json"),
        json!({
            "$schema":crate::agent::MCP_SCHEMA,
            "mcpServers":{"second":{"type":"streamable-http","url":"https://example.org/two"},
                          "first":{"type":"streamable-http","url":"https://example.org/one"}}
        })
        .to_string(),
    )
    .unwrap();
    let manifest = super::read_manifest(&path).unwrap();
    assert_eq!(manifest.id.to_string(), "marketplace/sample");
    assert_eq!(
        manifest
            .capabilities
            .iter()
            .map(|c| (c.id.as_str(), c.path.as_str()))
            .collect::<Vec<_>>(),
        [
            ("sample", "skills/sample"),
            ("first", "mcp.json"),
            ("second", "mcp.json")
        ]
    );
    crate::package::load_package(root, &manifest).unwrap();
    plugin["extensions"][crate::agent::NAMESPACE]["capabilities"] =
        json!([{"kind":"mcp","id":"other","path":"other.json"}]);
    std::fs::write(&path, plugin.to_string()).unwrap();
    assert!(
        super::read_manifest(&path)
            .unwrap_err()
            .contains("discovered")
    );
    plugin["schemaVersion"] = json!(2);
    std::fs::write(&path, plugin.to_string()).unwrap();
    assert!(
        super::read_manifest(&path)
            .unwrap_err()
            .contains("schemaVersion")
    );
}

#[test]
fn previews_are_signed_separately_and_bind_only_declared_servers() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    for file in ["README.md", "LICENSE"] {
        std::fs::write(root.join(file), "Sample").unwrap();
    }
    std::fs::write(
        root.join("mcp.json"),
        json!({
            "$schema": crate::agent::MCP_SCHEMA,
            "mcpServers": {
                "public": {"type":"streamable-http", "url":"https://example.org/public"},
                "private": {"type":"streamable-http", "url":"https://example.org/private"}
            }
        })
        .to_string(),
    )
    .unwrap();
    std::fs::create_dir(root.join("connectors")).unwrap();
    std::fs::write(
        root.join("connectors/team.json"),
        json!({
            "id":"team","displayName":"Team","mcpServer":"private","authentication":"oauth"
        })
        .to_string(),
    )
    .unwrap();
    let path = root.join("plugin.json");
    let read = |previews: Value| {
        let plugin = json!({
            "$schema":crate::agent::SCHEMA, "name":"demo", "version":"1.0.0", "description":"Demo",
            "extensions":{(crate::agent::NAMESPACE):{
                "publisher":"example","packageType":"plugin","source":"thirdParty","displayName":"Demo",
                "mcpPreviews":previews,
                "capabilities":[{"kind":"connector","id":"team","path":"connectors/team.json"}]
            }}
        });
        std::fs::write(&path, plugin.to_string()).unwrap();
        super::read_manifest(&path)
    };
    for invalid in [
        json!({"missing":{"tools":["list"]}}),
        json!({"public":{"tools":["list","list"]}}),
        json!({"public":{"tools":["bad name"]}}),
        json!({"public":{"tools":[],"connectors":{"team":"Other"}}}),
        json!({"public":{"tools":[],"label":{"zh-CN":"检索"}}}),
        json!({"public":{"tools":[],"description":{"en":"bad\ntext"}}}),
    ] {
        assert!(read(invalid).is_err());
    }
    let preview = json!({"label":{"en":"Search","zh-CN":"检索"},"tools":["find","get"]});
    let manifest = read(json!({"public":preview})).unwrap();
    let snapshot = crate::package::load_package(root, &manifest).unwrap();
    let signed = crate::metadata::package_metadata(&manifest, &snapshot);
    assert!(
        signed["marketplaceCatalog"]["manifest"]
            .get("mcpPreviews")
            .is_none()
    );
    let entries = &signed["marketplaceMcpPreviews"];
    assert_eq!(entries["public"]["label"], preview["label"]);
    assert_eq!(entries["public"]["tools"], preview["tools"]);
    assert_eq!(entries["public"]["hosting"], "public_hosted");
    assert_eq!(entries["public"]["mcp_url"], "https://example.org/public");
    assert_eq!(
        entries["private"],
        json!({"tools":[],"connectors":{"team":"Team"},"hosting":"private_hosted","mcp_url":"https://example.org/private"})
    );
}

#[test]
fn flat_server_fields_are_unambiguous_and_transport_supplies_hosting() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    for file in ["README.md", "LICENSE"] {
        std::fs::write(root.join(file), "Demo").unwrap();
    }
    std::fs::create_dir(root.join("server")).unwrap();
    let script = root.join("server/search.py");
    std::fs::write(&script, "#!/usr/bin/env python3\n").unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&script, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    let read = |servers: Value, fields: Value| {
        std::fs::write(
            root.join("mcp.json"),
            json!({
                "$schema":crate::agent::MCP_SCHEMA,"mcpServers":servers
            })
            .to_string(),
        )
        .unwrap();
        let mut listing = json!({"publisher":"example","packageType":"plugin","source":"thirdParty","displayName":"Demo"});
        listing
            .as_object_mut()
            .unwrap()
            .extend(fields.as_object().unwrap().clone());
        let manifest = json!({
            "$schema":crate::agent::SCHEMA,"name":"demo","version":"1.0.0","description":"Demo",
            "extensions":{(crate::agent::NAMESPACE):listing}
        });
        std::fs::write(root.join("plugin.json"), manifest.to_string()).unwrap();
        super::read_manifest(&root.join("plugin.json"))
    };
    let local = json!({"type":"stdio","command":"./server/search.py"});
    let http = json!({"type":"streamable-http","url":"https://example.org/mcp?private=value"});
    let lock = json!({"type":"python","version":"~3.13.0","dependencies":[]});
    for invalid in [
        json!({"mcp_runtimes":lock,"mcpRuntimes":{"search":lock}}),
        json!({"mcp_runtimes":lock,"mcpRuntimes":{}}),
        json!({"mcp_runtimes":null}),
        json!({"tools":["a"],"mcpPreviews":{}}),
        json!({"tools":null}),
        json!({"tools":["a"],"mcpPreviews":{"search":{"tools":["a"]}}}),
        json!({"tools":["a","a"]}),
        json!({"api_url":"http://api.example.org"}),
        json!({"api_url":"https://user:secret@api.example.org"}),
        json!({"api_url":"https://api.example.org?token=secret"}),
        json!({"api_url":"https://api.example.org#secret"}),
        json!({"api_url":"https://api.example.org","mcpPreviews":{"search":{"tools":[]}}}),
        json!({"hosting":"local","mcp_url":null}),
    ] {
        assert!(read(json!({"search":local}), invalid).is_err());
    }
    for fields in [
        json!({"tools":["a"]}),
        json!({"mcp_runtimes":lock}),
        json!({"api_url":"https://api.example.org"}),
    ] {
        assert!(read(json!({"search":local,"another":http}), fields).is_err());
    }
    assert!(read(json!({"search":http}), json!({"mcp_runtimes":lock})).is_err());
    let manifest = read(
        json!({"search":local}),
        json!({"api_url":"https://api.example.org"}),
    )
    .unwrap();
    let snapshot = crate::package::load_package(root, &manifest).unwrap();
    let signed = crate::metadata::package_metadata(&manifest, &snapshot);
    assert_eq!(
        signed["marketplaceMcpPreviews"]["search"],
        json!({"api_url":"https://api.example.org","tools":[],"mcp_url":null,"hosting":"local"})
    );
    assert_eq!(
        signed["marketplaceMcpPermissions"]["search"],
        json!([{"type":"process","executable":"server/search.py"}])
    );
    for (server, fields, hosting) in [
        (
            local,
            json!({"tools":["find"],"mcp_runtimes":lock}),
            "local",
        ),
        (
            http,
            json!({"tools":["find"],"api_url":null}),
            "search_hosted",
        ),
    ] {
        let manifest = read(json!({"search":server}), fields).unwrap();
        let snapshot = crate::package::load_package(root, &manifest).unwrap();
        let signed = crate::metadata::package_metadata(&manifest, &snapshot);
        if hosting == "search_hosted" {
            assert_eq!(
                signed["marketplaceMcpPermissions"]["search"],
                json!([{"type":"network","hosts":["example.org"]}])
            );
        }
        assert_eq!(
            signed["marketplaceMcpPreviews"]["search"],
            json!({"tools":["find"],"mcp_url":null,"hosting":hosting})
        );
    }
}

#[test]
fn portable_agent_plugin_needs_no_ash_namespace_and_keeps_stdio_placeholders() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    let path = root.join("plugin.json");
    let plugin = json!({
        "$schema":crate::agent::SCHEMA, "name":"example-integration","version":"1.2.3",
        "description":"Read tasks.", "privacyPolicyUrl":"https://example.org/policy",
        "termsOfServiceUrl":"https://example.org/terms"
    });
    std::fs::write(&path, plugin.to_string()).unwrap();
    let config = json!({"$schema":crate::agent::MCP_SCHEMA, "mcpServers":{"tasks":{
        "type":"stdio", "command":"./server/tasks", "args":["${PLUGIN_ROOT}/settings.json"],
        "env":{"CACHE_DIR":"${PLUGIN_DATA}/cache"}, "cwd":"${PLUGIN_DATA}",
        "extensions":{"org.example.tasks":{"key":true}}
    }}});
    let write = |value: &Value| std::fs::write(root.join("mcp.json"), value.to_string()).unwrap();
    write(&config);
    let manifest = crate::agent::parse(root, &plugin.to_string().into_bytes(), || {
        Ok("2026-12-01".into())
    })
    .unwrap();
    assert_eq!(manifest.display_name, "example-integration");
    assert_eq!(manifest.id.to_string(), "example/example-integration");
    assert!(manifest.overview.is_none());
    let process = json!({"type":"process","executable":"server/tasks"});
    let mut extra = plugin.clone();
    let network = json!({"type":"network","hosts":["api.example.org"]});
    extra["extensions"] = json!({"io.github.chogng.ash":{"permissions":[process,network]}});
    let parse = |value: &Value| {
        crate::agent::parse(root, value.to_string().as_bytes(), || {
            Ok("2026-12-01".into())
        })
    };
    assert_eq!(
        json!(parse(&extra).unwrap().mcp_previews["tasks"].requests),
        json!([network])
    );
    extra["extensions"]["io.github.chogng.ash"]["permissions"][1]["hosts"] =
        json!(["*.example.org"]);
    assert!(parse(&extra).is_err());
    let read = || crate::agent::definition(root, "tasks");
    let crate::package::McpDefinition::Stdio { args, .. } = read().unwrap() else {
        panic!("expected stdio")
    };
    assert_eq!(args, ["${PLUGIN_ROOT}/settings.json"]);
    for (key, value) in [
        ("env", json!({"PLUGIN_ROOT":"."})),
        ("env", json!({"PLUGIN_DATA":"/tmp"})),
        ("env", json!({"KEY":false})),
        ("cwd", json!("${PLUGIN_DATA}/../etc")),
        ("cwd", json!("/tmp")),
        ("cwd", Value::Null),
        ("extensions", json!({"org.example":false})),
    ] {
        let mut wrong = config.clone();
        wrong["mcpServers"]["tasks"][key] = value;
        write(&wrong);
        assert!(read().is_err(), "{key}");
    }
    let old = |value: &Value| value.to_string().replace("/1.1.0/", "/1.0.0/");
    std::fs::write(root.join("mcp.json"), old(&config)).unwrap();
    assert!(read().is_err());
    write(&config);
    std::fs::write(&path, old(&plugin)).unwrap();
    assert!(read().is_err());
    assert!(crate::agent::check_new_source(old(&plugin).as_bytes()).is_err());
    assert!(
        crate::agent::check_new_source(
            br#"{"id":"sample","summary":"Summary","description":"Text"}"#
        )
        .is_err()
    );
}
