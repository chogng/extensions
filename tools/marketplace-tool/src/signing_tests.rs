use std::fs;

use super::*;

#[test]
fn http_delegation_alias_matches_the_tuf_encoded_metadata() {
    let root = tempfile::TempDir::new().unwrap();
    let metadata = root.path().join("metadata");
    fs::create_dir(&metadata).unwrap();
    let signed = br#"{"signed":"publisher"}"#;
    fs::write(metadata.join("publishers%2Fchogng.json"), signed).unwrap();

    write_http_delegation_aliases(&metadata, &["chogng".into()]).unwrap();

    assert_eq!(
        fs::read(metadata.join("publishers/chogng.json")).unwrap(),
        signed
    );
}
