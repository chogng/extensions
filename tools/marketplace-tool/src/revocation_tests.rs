use std::collections::BTreeSet;
use std::fs;

use zeta_plugins::InstalledPluginRef;
use zeta_plugins::PluginId;
use zeta_plugins::PluginPackageDigest;
use zeta_plugins::PluginVersion;

use super::parse_revocations;
use super::read_revocations;
use super::write_revocations;

#[test]
fn revocations_are_strict_exact_package_references() {
    let valid = br#"{
      "schemaVersion": 1,
      "revoked": [{
        "id": "chogng/review",
        "version": "1.0.0",
        "digest": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      }]
    }"#;
    assert_eq!(parse_revocations(valid).unwrap().len(), 1);

    let unknown = br#"{
      "schemaVersion": 1,
      "revoked": [{
        "id": "chogng/review",
        "version": "1.0.0",
        "digest": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "reason": "unsafe"
      }]
    }"#;
    assert!(parse_revocations(unknown).is_err());
}

#[test]
fn revocations_reject_conflicting_digests_for_one_exact_version() {
    let bytes = br#"{
      "schemaVersion": 1,
      "revoked": [
        {
          "id": "chogng/review",
          "version": "1.0.0",
          "digest": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        },
        {
          "id": "chogng/review",
          "version": "1.0.0",
          "digest": "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        }
      ]
    }"#;

    assert!(parse_revocations(bytes).is_err());
}

#[test]
fn revocations_replace_the_source_atomically_in_stable_order() {
    let root = tempfile::TempDir::new().unwrap();
    let path = root.path().join("revocations.json");
    fs::write(&path, br#"{"schemaVersion":1,"revoked":[]}"#).unwrap();
    let first = InstalledPluginRef {
        id: PluginId::new("chogng/first").unwrap(),
        version: PluginVersion::new("1.0.0").unwrap(),
        digest: PluginPackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
    };
    let second = InstalledPluginRef {
        id: PluginId::new("chogng/second").unwrap(),
        version: PluginVersion::new("2.0.0").unwrap(),
        digest: PluginPackageDigest::new(format!("sha256:{}", "b".repeat(64))).unwrap(),
    };

    write_revocations(&path, &BTreeSet::from([second.clone(), first.clone()])).unwrap();

    assert_eq!(
        read_revocations(&path).unwrap(),
        BTreeSet::from([first, second])
    );
    assert!(fs::read(&path).unwrap().ends_with(b"\n"));
}
