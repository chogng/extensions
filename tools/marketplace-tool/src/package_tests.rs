use std::fs;
use std::path::PathBuf;

use tempfile::TempDir;
use zeta_plugins::PluginId;
use zeta_plugins::PluginVersion;

use super::write_package;
use crate::validate::Submission;

fn template_submission() -> Submission {
    Submission {
        root: PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../templates/plugin"),
        publisher: "chogng".into(),
        id: PluginId::new("chogng/example-plugin").expect("valid ID"),
        version: PluginVersion::new("0.1.0").expect("valid version"),
    }
}

#[test]
fn archives_are_byte_for_byte_deterministic() {
    let first = TempDir::new().expect("first output");
    let second = TempDir::new().expect("second output");
    let first = write_package(&template_submission(), first.path()).expect("first package");
    let second = write_package(&template_submission(), second.path()).expect("second package");

    assert_eq!(
        fs::read(first.path).expect("first bytes"),
        fs::read(second.path).expect("second bytes")
    );
}
