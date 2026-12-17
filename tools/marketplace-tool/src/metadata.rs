use std::collections::HashMap;

use serde_json::Value;
use serde_json::json;

use crate::model::PackageManifest;
use crate::model::PackageSnapshot;
use crate::model::Submission;

impl Submission {
    pub(crate) fn signed_metadata(&self) -> HashMap<String, Value> {
        let mut fields = package_metadata(&self.manifest, &self.snapshot);
        if let Some(rank) = self.recommendation_rank {
            let listing = fields
                .get_mut("marketplaceListing")
                .expect("validated recommendation");
            listing["recommendationRank"] = json!(rank);
        }
        if self.unlisted {
            fields.insert("marketplaceUnlisted".into(), Value::Bool(true));
        }
        fields
    }
}

/// Project the validated release into the existing TUF v1 fields. Strict clients
/// expect an English string and no website options in the signed manifest.
pub(crate) fn package_metadata(
    manifest: &PackageManifest,
    snapshot: &PackageSnapshot,
) -> HashMap<String, Value> {
    let mut fields = HashMap::new();
    fields.insert(
        "marketplacePackage".into(),
        json!({
            "schemaVersion": 1,
            "id": manifest.id,
            "version": manifest.version,
            "packageDigest": snapshot.digest,
        }),
    );

    if manifest
        .capabilities
        .iter()
        .any(|c| c.kind == crate::model::CapabilityKind::Mcp)
    {
        fields.insert(
            "marketplaceMcpDownloads".into(),
            json!(snapshot.mcp_downloads),
        );
    }
    let mut catalog = json!({
        "schemaVersion": 1,
        "manifest": manifest,
        "consumerMetadata": snapshot.consumer_metadata,
        "packageFileCount": snapshot.stats.file_count,
        "packageSizeBytes": snapshot.stats.total_bytes,
    });
    let public = catalog["manifest"]
        .as_object_mut()
        .expect("manifest is an object");
    // Keep the strict v1 catalog readable by clients that predate CLI.
    // The signed ID list distinguishes CLI launchers from other executables.
    let mut cli = Vec::new();
    for entry in public["capabilities"].as_array_mut().expect("capabilities") {
        if entry["kind"] == "cli" {
            cli.push(entry["id"].clone());
            entry["kind"] = json!("executable");
        }
    }
    if !cli.is_empty() {
        fields.insert("marketplaceCli".into(), Value::Array(cli));
    }
    // Keep preview copy and connector bindings out of strict v1 manifests.
    public.remove("mcpPreviews");
    if !snapshot.mcp_previews.is_empty() {
        let mut previews = json!(snapshot.mcp_previews);
        let mut requests = serde_json::Map::new();
        for (id, preview) in &snapshot.mcp_previews {
            previews[id]["mcp_url"] = json!(preview.mcp_url);
            previews[id]["hosting"] = json!(preview.hosting);
            if !preview.requests.is_empty() {
                requests.insert(id.clone(), json!(preview.requests));
            }
        }
        if !requests.is_empty() {
            fields.insert("marketplaceMcpPermissions".into(), Value::Object(requests));
        }
        fields.insert("marketplaceMcpPreviews".into(), previews);
    }
    public.remove("homepage");
    public.remove("showDownloadCount");
    // Strict v1 clients only accept upstream on standalone MCP targets.
    // Imported plugins keep the verified record in their signed plugin.json.
    if manifest.package_type == crate::model::PackageType::Plugin {
        public.remove("upstream");
    }
    if let Some(overview) = public.remove("overview") {
        let descriptions = public["description"].take();
        public["description"] = json!(manifest.description.english());
        let mut listing = json!({ "description": descriptions, "overview": overview });
        for key in ["developer", "updatedAt"] {
            if let Some(value) = public.remove(key) {
                listing[key] = value;
            }
        }
        fields.insert("marketplaceListing".into(), listing);
    }
    fields.insert("marketplaceCatalog".into(), catalog);
    fields
}
