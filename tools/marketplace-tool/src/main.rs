use std::env;
use std::path::Path;
use std::process;

mod agent;
mod build;
mod docs;
mod history;
mod homepage;
mod icon;
mod import_mcp;
mod language_index;
mod layout;
mod mcp_runtime;
mod metadata;
mod model;
mod package;
mod revocation;
mod signing;
mod translations;
mod validate;
mod verify;

fn main() {
    if let Err(error) = run() {
        eprintln!("marketplace operation failed: {error}");
        process::exit(1);
    }
}

fn run() -> Result<(), String> {
    let arguments = env::args().skip(1).collect::<Vec<_>>();
    match arguments.as_slice() {
        [command, root, output] if command == "translation-source" => {
            let repo = validate::validate_repository(Path::new(root))?;
            let bytes = serde_json::to_vec_pretty(&translations::extract(&repo.submissions))
                .map_err(|e| e.to_string())?;
            std::fs::write(output, bytes).map_err(|e| e.to_string())
        }
        [command, output] if command == "build-docs" => homepage::write_docs(Path::new(output)),
        [command, repository_root] if command == "validate" => {
            validate::validate_repository(Path::new(repository_root))?;
            Ok(())
        }
        [command, repository_root, selector] if command == "validate" => {
            let release = layout::ReleasePaths::from_selector(selector)?;
            validate::validate_selected(Path::new(repository_root), &[release])
        }
        [command, repository_root, base_revision] if command == "validate-changed" => {
            history::validate_changed(Path::new(repository_root), base_revision)
        }
        [command, repository_root, base_revision] if command == "check-history" => {
            history::check_release_history(
                Path::new(repository_root),
                base_revision,
                history::TrustedRootChange::Reject,
            )
        }
        [command, repository_root, base_revision, flag]
            if command == "check-history" && flag == "--allow-trust-root-rotation" =>
        {
            history::check_release_history(
                Path::new(repository_root),
                base_revision,
                history::TrustedRootChange::AllowReviewedRotation,
            )
        }
        [command, repository_root, id, version] if command == "revoke" => {
            revocation::revoke_package(Path::new(repository_root), id, version)
        }
        [command, key_root, trusted_root] if command == "init-keys" => {
            signing::initialize_keys(Path::new(key_root), Path::new(trusted_root))
        }
        [
            command,
            repository_root,
            key_root,
            trusted_root,
            output_root,
            metadata_version,
        ] if command == "build" => {
            let metadata_version = metadata_version
                .parse::<u64>()
                .map_err(|_| "metadata version must be a positive integer".to_owned())?;
            build::build_distribution(
                Path::new(repository_root),
                Path::new(key_root),
                Path::new(trusted_root),
                Path::new(output_root),
                metadata_version,
            )
        }
        [command, repository_root, distribution_root, trusted_root] if command == "verify" => {
            verify::verify_distribution(
                Path::new(repository_root),
                Path::new(distribution_root),
                Path::new(trusted_root),
            )
        }
        [command, repository_root, publisher, server_name, version] if command == "import-mcp" => {
            import_mcp::import_official_registry_server(
                Path::new(repository_root),
                publisher,
                server_name,
                version,
            )
        }
        _ => Err(usage().into()),
    }
}

fn usage() -> &'static str {
    "usage:\n  marketplace-tool translation-source <repository-root> <output>\n  marketplace-tool build-docs <site-root>\n  marketplace-tool validate <repository-root> [<family>/<name>/<version>]\n  marketplace-tool validate-changed <repository-root> <base-revision>\n  marketplace-tool check-history <repository-root> <base-revision> [--allow-trust-root-rotation]\n  marketplace-tool revoke <repository-root> <package-id> <version>\n  marketplace-tool init-keys <key-root> <trusted-root-output>\n  marketplace-tool build <repository-root> <key-root> <trusted-root> <output-root> <metadata-version>\n  marketplace-tool verify <repository-root> <distribution-root> <trusted-root>\n  marketplace-tool import-mcp <repository-root> <publisher> <server-name> <version|latest>"
}
