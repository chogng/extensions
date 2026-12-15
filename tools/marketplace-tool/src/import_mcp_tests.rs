use std::fs;

use tempfile::tempdir;

use super::RegistryResponse;
use super::prepare_import;
use super::registry_record_url;

const REMOTE_RECORD: &str = r#"{
  "server": {
    "name": "ac.example/docs-mcp",
    "title": "Example Docs",
    "description": "Search the example documentation.",
    "repository": {"url": "https://github.com/example/docs", "source": "github"},
    "version": "1.2.3",
    "remotes": [{"type": "streamable-http", "url": "https://docs.example.com/mcp"}]
  },
  "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}
}"#;

const NPM_RECORD: &str = r#"{
  "server": {
    "name": "io.github.example/tools-mcp",
    "description": "Example local tools.",
    "version": "2.1.0",
    "packages": [{
      "registryType": "npm",
      "identifier": "@example/tools-mcp",
      "version": "2.1.0",
      "transport": {"type": "stdio"}
    }]
  },
  "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}
}"#;

#[test]
fn prepares_remote_registry_package_with_fixed_provenance() {
    let repository = tempdir().unwrap();
    let requested = registry_record_url("ac.example/docs-mcp", "latest").unwrap();
    let response: RegistryResponse = serde_json::from_str(REMOTE_RECORD).unwrap();
    let prepared = prepare_import(
        repository.path(),
        "marketplace",
        "ac.example/docs-mcp",
        "latest",
        &requested,
        response,
    )
    .unwrap();
    prepared.write().unwrap();
    let manifest =
        crate::validate::read_manifest(&prepared.package_root.join("plugin.json")).unwrap();
    let snapshot = crate::package::load_package(&prepared.package_root, &manifest).unwrap();
    let fields = crate::metadata::package_metadata(&manifest, &snapshot);
    let public = &fields["marketplaceCatalog"]["manifest"];
    assert_eq!(public["packageType"], "plugin");
    assert_eq!(public["capabilities"][0]["kind"], "mcp");
    assert!(public.get("upstream").is_none());

    let catalog = fs::read_to_string(
        repository
            .path()
            .join("src/plugins/docs-mcp/1.2.3/plugin.json"),
    )
    .unwrap();
    assert!(catalog.contains("\"registry\": \"officialMcp\""));
    assert!(catalog.contains("ac.example/docs-mcp"));
    assert!(!catalog.contains("\"license\""));
    assert!(prepared.package_root.join("LICENSE").is_file());
    let definition = fs::read_to_string(
        repository
            .path()
            .join("src/plugins/docs-mcp/1.2.3/mcp.json"),
    )
    .unwrap();
    assert!(definition.contains("https://docs.example.com/mcp"));

    let mut standalone = manifest.clone();
    standalone.package_type = crate::model::PackageType::Mcp;
    assert!(
        standalone
            .validate_new_release()
            .unwrap_err()
            .contains("src/plugins")
    );
    let mut without_server = manifest;
    without_server.capabilities.clear();
    assert!(without_server.validate().unwrap_err().contains("upstream"));
}

#[test]
fn prepares_exact_npm_launcher_and_refuses_overwrite() {
    let repository = tempdir().unwrap();
    let record_url = registry_record_url("io.github.example/tools-mcp", "2.1.0").unwrap();
    let response: RegistryResponse = serde_json::from_str(NPM_RECORD).unwrap();
    let prepared = prepare_import(
        repository.path(),
        "marketplace",
        "io.github.example/tools-mcp",
        "2.1.0",
        &record_url,
        response,
    )
    .unwrap();
    prepared.write().unwrap();
    let manifest =
        crate::validate::read_manifest(&prepared.package_root.join("plugin.json")).unwrap();
    crate::package::load_package(&prepared.package_root, &manifest).unwrap();

    let launcher = fs::read_to_string(
        repository
            .path()
            .join("src/plugins/tools-mcp/2.1.0/server/launch-mcp"),
    )
    .unwrap();
    assert!(launcher.contains("@example/tools-mcp@2.1.0"));
    assert!(!launcher.contains("latest"));
    assert!(prepared.write().unwrap_err().contains("never overwritten"));
}

#[test]
fn rejects_registry_entry_with_required_configuration() {
    let value = NPM_RECORD.replace(
        "\"transport\": {\"type\": \"stdio\"}",
        "\"transport\": {\"type\": \"stdio\"}, \"environmentVariables\": [{\"name\": \"TOKEN\", \"isRequired\": true}]",
    );
    let response: RegistryResponse = serde_json::from_str(&value).unwrap();
    let repository = tempdir().unwrap();
    let error = prepare_import(
        repository.path(),
        "marketplace",
        "io.github.example/tools-mcp",
        "2.1.0",
        "https://registry.modelcontextprotocol.io/fixed",
        response,
    )
    .err()
    .unwrap();
    assert!(error.contains("no directly importable transport"));
}
