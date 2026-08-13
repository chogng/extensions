use std::path::PathBuf;

use zeta_plugins::PluginId;
use zeta_plugins::PluginVersion;

use super::validate_plugin;

fn template_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../templates/plugin")
}

#[test]
fn canonical_template_passes_real_zeta_validation() {
    validate_plugin(&template_root(), None).expect("canonical template should validate");
}

#[test]
fn submission_directory_identity_must_match_manifest() {
    let expected_id = PluginId::new("chogng/different-plugin").expect("valid expected ID");
    let expected_version = PluginVersion::new("0.1.0").expect("valid expected version");
    let error = validate_plugin(&template_root(), Some((&expected_id, &expected_version)))
        .expect_err("mismatched directory identity should fail");

    assert!(error.contains("does not match directory identity"));
}
