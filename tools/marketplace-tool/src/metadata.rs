use std::collections::HashMap;

use serde_json::Value;
use serde_json::json;

use crate::model::PackageManifest;
use crate::model::PackageSnapshot;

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
    public.remove("homepage");
    public.remove("showDownloadCount");
    if let Some(overview) = public.remove("overview") {
        let descriptions = public["description"].take();
        public["description"] = json!(manifest.description.english());
        fields.insert(
            "marketplaceListing".into(),
            json!({
                "description": descriptions,
                "overview": overview,
            }),
        );
    }
    fields.insert("marketplaceCatalog".into(), catalog);
    fields
}
