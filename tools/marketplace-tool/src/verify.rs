use std::collections::BTreeSet;
use std::fs;
use std::path::Path;
use std::path::PathBuf;
use std::sync::Arc;

use url::Url;
use zeta_http_client::HttpClient;
use zeta_http_client::HttpClientError;
use zeta_http_client::HttpRequest;
use zeta_http_client::HttpResponse;
use zeta_plugin_marketplace::RemotePluginMarketplace;
use zeta_plugin_marketplace::RemotePluginMarketplaceConfig;
use zeta_plugins::PluginMarketplaceId;

use crate::validate::validate_repository;

pub(crate) fn verify_distribution(
    repository_root: &Path,
    distribution_root: &Path,
    trusted_root: &Path,
) -> Result<(), String> {
    let expected = validate_repository(repository_root)?
        .into_iter()
        .map(|submission| (submission.id, submission.version))
        .collect::<BTreeSet<_>>();
    let trusted_root =
        fs::read(trusted_root).map_err(|error| format!("trusted root cannot be read: {error}"))?;
    let cache = tempfile::TempDir::new()
        .map_err(|error| format!("verification cache cannot be created: {error}"))?;
    let config = RemotePluginMarketplaceConfig::new(
        PluginMarketplaceId::new("zeta")
            .map_err(|error| format!("Marketplace ID is invalid: {error}"))?,
        Url::parse("https://marketplace.invalid/metadata/")
            .map_err(|error| format!("verification metadata URL is invalid: {error}"))?,
        Url::parse("https://marketplace.invalid/targets/")
            .map_err(|error| format!("verification targets URL is invalid: {error}"))?,
        trusted_root,
        cache.path(),
    )
    .map_err(|error| format!("remote Marketplace configuration is invalid: {error}"))?;
    let marketplace = RemotePluginMarketplace::new(
        config,
        Arc::new(DistributionClient {
            root: distribution_root.to_path_buf(),
        }),
    );
    let snapshot = marketplace
        .sync()
        .map_err(|error| format!("Zeta rejected the signed distribution: {error}"))?;
    let actual = snapshot
        .marketplace()
        .list()
        .into_iter()
        .map(|entry| {
            let package = entry.package_ref();
            (package.id.clone(), package.version.clone())
        })
        .collect::<BTreeSet<_>>();
    if actual != expected {
        return Err(format!(
            "verified Marketplace contents do not match submissions: expected {expected:?}, got {actual:?}"
        ));
    }
    println!(
        "Zeta accepted metadata version {} and {} Plugin package(s)",
        snapshot.targets_version(),
        actual.len()
    );
    Ok(())
}

struct DistributionClient {
    root: PathBuf,
}

impl HttpClient for DistributionClient {
    fn execute(&self, request: &HttpRequest) -> Result<HttpResponse, HttpClientError> {
        let url = Url::parse(request.url())
            .map_err(|_| HttpClientError::InvalidRequest("invalid verification URL".into()))?;
        let relative = url.path().trim_start_matches('/');
        let candidate = self.root.join(relative);
        match fs::read(candidate) {
            Ok(bytes) => Ok(HttpResponse::new(200, Vec::new(), bytes)),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                Ok(HttpResponse::new(404, Vec::new(), Vec::new()))
            }
            Err(_) => Err(HttpClientError::Transport(
                "distribution fixture read failed".into(),
            )),
        }
    }
}
