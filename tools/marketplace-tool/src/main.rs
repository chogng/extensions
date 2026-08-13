use std::env;
use std::path::Path;
use std::process;

mod package;
mod signing;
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
        [command, repository_root] if command == "validate" => {
            validate::validate_repository(Path::new(repository_root)).map(|_| ())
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
            signing::build_distribution(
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
        _ => Err(usage().into()),
    }
}

fn usage() -> &'static str {
    "usage:\n  marketplace-tool validate <repository-root>\n  marketplace-tool init-keys <key-root> <trusted-root-output>\n  marketplace-tool build <repository-root> <key-root> <trusted-root> <output-root> <metadata-version>\n  marketplace-tool verify <repository-root> <distribution-root> <trusted-root>"
}
