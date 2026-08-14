use serde_json::Value;

use crate::model::ExactPackageRef;
use crate::model::PackageManifest;
use crate::model::PackageSnapshot;

pub(crate) fn package_identity_metadata(package: &ExactPackageRef) -> Value {
    serde_json::json!({
        "schemaVersion": 1,
        "id": package.id,
        "version": package.version,
        "packageDigest": package.digest,
    })
}

pub(crate) fn package_catalog_metadata(
    manifest: &PackageManifest,
    snapshot: &PackageSnapshot,
) -> Value {
    serde_json::json!({
        "schemaVersion": 1,
        "manifest": manifest,
        "consumerMetadata": snapshot.consumer_metadata,
        "packageFileCount": snapshot.stats.file_count,
        "packageSizeBytes": snapshot.stats.total_bytes,
    })
}
