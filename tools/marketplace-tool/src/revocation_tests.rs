use std::collections::BTreeSet;
use std::fs;

use super::parse_revocations;
use super::read_revocations;
use super::validate_revocation_source;
use super::write_revocations;
use crate::model::ExactPackageRef;
use crate::model::PackageDigest;
use crate::model::PackageId;
use crate::model::PackageVersion;

#[test]
fn revocations_are_strict_exact_package_references() {
    let valid = br#"{
      "schemaVersion": 1,
      "revoked": [{
        "id": "example/review",
        "version": "1.0.0",
        "digest": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      }]
    }"#;
    assert_eq!(parse_revocations(valid).unwrap().len(), 1);

    let unknown = br#"{
      "schemaVersion": 1,
      "revoked": [{
        "id": "example/review",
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
          "id": "example/review",
          "version": "1.0.0",
          "digest": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        },
        {
          "id": "example/review",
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
    let first = ExactPackageRef {
        id: PackageId::new("example/first").unwrap(),
        version: PackageVersion::new("1.0.0").unwrap(),
        digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
    };
    let second = ExactPackageRef {
        id: PackageId::new("example/second").unwrap(),
        version: PackageVersion::new("2.0.0").unwrap(),
        digest: PackageDigest::new(format!("sha256:{}", "b".repeat(64))).unwrap(),
    };

    write_revocations(&path, &BTreeSet::from([second.clone(), first.clone()])).unwrap();

    assert_eq!(
        read_revocations(&path).unwrap(),
        BTreeSet::from([first, second])
    );
    assert!(fs::read(&path).unwrap().ends_with(b"\n"));
}

#[test]
fn revoked_versions_may_be_removed_from_active_source() {
    let root = tempfile::TempDir::new().unwrap();
    fs::create_dir_all(root.path().join("revocations")).unwrap();
    fs::write(
        root.path().join("revocations/revocations.json"),
        br#"{"schemaVersion":1,"revoked":[{"id":"example/review","version":"1.0.0","digest":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}"#,
    )
    .unwrap();

    validate_revocation_source(root.path(), &mut []).unwrap();
}
