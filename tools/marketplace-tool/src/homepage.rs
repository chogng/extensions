use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fs;
use std::path::Path;

use serde::Deserialize;
use serde::Serialize;
use url::Url;

use crate::layout::RepositoryLayout;
use crate::model::PackageType;
use crate::model::Submission;
use crate::model::UiTarget;

pub(crate) const HOMEPAGE_FILE: &str = "index.html";
pub(crate) const CONTRIBUTION_PAGE_FILE: &str = "contributeschema/index.html";
pub(crate) const CATALOG_DATA_FILE: &str = "catalog-data.json";
pub(crate) const CATALOG_SCRIPT_FILE: &str = "catalog.js";
pub(crate) const CATALOG_STYLE_FILE: &str = "catalog.css";
const DISPLAY_CONFIG_PATH: &str = "site/catalog-display.json";
const HOMEPAGE_TEMPLATE: &str = include_str!("../../../site/index.html");
const CONTRIBUTION_PAGE_TEMPLATE: &str = include_str!("../../../site/contributeschema/index.html");
pub(crate) const CATALOG_SCRIPT: &str = include_str!("../../../site/catalog.js");
pub(crate) const CATALOG_STYLE: &str = include_str!("../../../site/catalog.css");

pub(crate) fn write_homepage(
    submissions: &[Submission],
    repository_root: &Path,
    output_root: &Path,
) -> Result<(), String> {
    let display = read_display_config(repository_root, submissions)?;
    fs::write(
        output_root.join(HOMEPAGE_FILE),
        HOMEPAGE_TEMPLATE.as_bytes(),
    )
    .map_err(|error| format!("Marketplace homepage cannot be written: {error}"))?;
    fs::write(
        output_root.join(CATALOG_DATA_FILE),
        catalog_data_bytes(submissions, &display),
    )
    .map_err(|error| format!("Marketplace catalog data cannot be written: {error}"))?;
    fs::write(
        output_root.join(CATALOG_SCRIPT_FILE),
        CATALOG_SCRIPT.as_bytes(),
    )
    .map_err(|error| format!("Marketplace catalog script cannot be written: {error}"))?;
    fs::write(
        output_root.join(CATALOG_STYLE_FILE),
        CATALOG_STYLE.as_bytes(),
    )
    .map_err(|error| format!("Marketplace catalog stylesheet cannot be written: {error}"))?;

    let contribution_path = output_root.join(CONTRIBUTION_PAGE_FILE);
    if let Some(parent) = contribution_path.parent() {
        fs::create_dir_all(parent)
            .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    }
    fs::write(contribution_path, contribution_bytes())
        .map_err(|error| format!("Marketplace contribution page cannot be written: {error}"))?;
    Ok(())
}
#[cfg(test)]
pub(crate) fn homepage_bytes(_submissions: &[Submission]) -> Vec<u8> {
    HOMEPAGE_TEMPLATE.as_bytes().to_vec()
}

pub(crate) fn contribution_bytes() -> Vec<u8> {
    CONTRIBUTION_PAGE_TEMPLATE.as_bytes().to_vec()
}

pub(crate) fn homepage_bytes_from_repository(
    submissions: &[Submission],
    repository_root: &Path,
) -> Result<Vec<u8>, String> {
    read_display_config(repository_root, submissions)?;
    Ok(HOMEPAGE_TEMPLATE.as_bytes().to_vec())
}

pub(crate) fn catalog_data_bytes_from_repository(
    submissions: &[Submission],
    repository_root: &Path,
) -> Result<Vec<u8>, String> {
    let display = read_display_config(repository_root, submissions)?;
    Ok(catalog_data_bytes(submissions, &display))
}

pub(crate) fn validate_display_config(
    submissions: &[Submission],
    repository_root: &Path,
) -> Result<(), String> {
    read_display_config(repository_root, submissions)?;
    println!(
        "validated presentation controls for {} package card(s)",
        latest_submissions(submissions).len()
    );
    Ok(())
}

#[derive(Clone, Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct PackageCardDisplay {
    show_download_count: bool,
    #[serde(default)]
    external_url: Option<String>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct CatalogPackage {
    package_reference: String,
    id: String,
    version: String,
    package_type: String,
    source: String,
    display_name: String,
    description: String,
    license: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    ui_targets: Option<Vec<UiTarget>>,
    capability_count: usize,
    capability_summary: String,
    language_count: usize,
    icon_slug: Option<String>,
    icon_initials: String,
    download_url: String,
    release_tag: String,
    release_asset: String,
    show_download_count: bool,
    external_url: Option<String>,
    search_text: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct HomepageDisplayConfig {
    schema_version: u32,
    packages: BTreeMap<String, PackageCardDisplay>,
}

fn read_display_config(
    repository_root: &Path,
    submissions: &[Submission],
) -> Result<BTreeMap<String, PackageCardDisplay>, String> {
    let path = repository_root.join(DISPLAY_CONFIG_PATH);
    let bytes =
        fs::read(&path).map_err(|error| format!("{} cannot be read: {error}", path.display()))?;
    let config: HomepageDisplayConfig = serde_json::from_slice(&bytes)
        .map_err(|error| format!("{} is invalid: {error}", path.display()))?;
    if config.schema_version != 1 {
        return Err(format!("{} schemaVersion must be 1", path.display()));
    }
    let known = submissions
        .iter()
        .map(|submission| format!("{}@{}", submission.manifest.id, submission.manifest.version))
        .collect::<BTreeSet<_>>();
    if let Some(unknown) = config
        .packages
        .keys()
        .find(|package| !known.contains(*package))
    {
        return Err(format!(
            "{} configures unknown package card '{unknown}'",
            path.display()
        ));
    }
    for (package_reference, card) in &config.packages {
        if let Some(external_url) = card.external_url.as_deref() {
            validate_external_url(&path, package_reference, external_url)?;
        }
    }
    Ok(config.packages)
}

fn validate_external_url(path: &Path, package_reference: &str, value: &str) -> Result<(), String> {
    let parsed = Url::parse(value).map_err(|error| {
        format!(
            "{} externalUrl for '{package_reference}' is invalid: {error}",
            path.display()
        )
    })?;
    if parsed.scheme() != "https"
        || parsed.host_str().is_none()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
    {
        return Err(format!(
            "{} externalUrl for '{package_reference}' must be an https URL without credentials",
            path.display()
        ));
    }
    Ok(())
}

fn catalog_data_bytes(
    submissions: &[Submission],
    display: &BTreeMap<String, PackageCardDisplay>,
) -> Vec<u8> {
    let packages = latest_submissions(submissions)
        .into_iter()
        .map(|submission| catalog_package(submission, display))
        .collect::<Vec<_>>();
    serde_json::to_vec_pretty(&packages).expect("catalog package data is serializable")
}

fn latest_submissions(submissions: &[Submission]) -> Vec<&Submission> {
    let mut latest = BTreeMap::<String, &Submission>::new();
    for submission in submissions {
        let package_id = submission.manifest.id.to_string();
        let is_newer = latest
            .get(&package_id)
            .is_none_or(|current| submission.manifest.version > current.manifest.version);
        if is_newer {
            latest.insert(package_id, submission);
        }
    }
    latest.into_values().collect()
}

fn catalog_package(
    submission: &Submission,
    display: &BTreeMap<String, PackageCardDisplay>,
) -> CatalogPackage {
    let manifest = &submission.manifest;
    let package_type = manifest.package_type.to_string();
    let source = manifest.source.to_string();
    let display_name = card_display_name(manifest);
    let package_id = manifest.id.to_string();
    let package_reference = format!("{package_id}@{}", manifest.version);
    let capability_summary = manifest
        .capabilities
        .iter()
        .map(|capability| capability.kind.to_string())
        .collect::<Vec<_>>()
        .join(" · ");
    let capability_search = manifest
        .capabilities
        .iter()
        .map(|capability| format!("{} {}", capability.kind, capability.id))
        .collect::<Vec<_>>()
        .join(" ");
    let language_search = manifest
        .languages
        .iter()
        .flat_map(|language| {
            [language.id.as_str(), language.display_name.as_str()]
                .into_iter()
                .chain(language.aliases.iter().map(String::as_str))
                .chain(language.file_extensions.iter().map(String::as_str))
        })
        .collect::<Vec<_>>()
        .join(" ");
    let search_text = format!(
        "{} {} {} {} {} {} {} {}",
        manifest.display_name,
        manifest.description,
        package_id,
        package_type,
        source,
        manifest.license,
        capability_search,
        language_search,
    )
    .to_lowercase();
    let release_key = release_key(&package_id);
    let release_tag = format!("package-{release_key}-v{}", manifest.version);
    let external_url = display
        .get(&package_reference)
        .and_then(|card| card.external_url.clone());
    let show_download_count = display
        .get(&package_reference)
        .is_none_or(|card| card.show_download_count);

    let package_target = RepositoryLayout::package_target(&manifest.id, &manifest.version)
        .expect("validated package target");

    CatalogPackage {
        package_reference,
        id: package_id.clone(),
        version: manifest.version.to_string(),
        package_type: package_type.clone(),
        source,
        display_name: display_name.clone(),
        description: manifest.description.clone(),
        license: manifest.license.clone(),
        ui_targets: manifest.ui_targets.clone(),
        capability_count: manifest.capabilities.len(),
        capability_summary,
        language_count: manifest.languages.len(),
        icon_slug: brand_icon_slug(&package_id).map(str::to_owned),
        icon_initials: package_initials(&display_name),
        download_url: format!("targets/{}", package_target.raw()),
        release_tag,
        release_asset: format!("{}.zip", manifest.version),
        show_download_count,
        external_url,
        search_text,
    }
}

fn card_display_name(manifest: &crate::model::PackageManifest) -> String {
    let display_name = if manifest.package_type == PackageType::Language {
        manifest
            .languages
            .first()
            .map(|language| language.display_name.as_str())
            .unwrap_or(&manifest.display_name)
    } else {
        &manifest.display_name
    };
    strip_type_suffix(display_name, manifest.package_type)
}

fn strip_type_suffix(display_name: &str, package_type: PackageType) -> String {
    let suffixes: &[&str] = match package_type {
        PackageType::Plugin => &[" Plugin"],
        PackageType::Skill => &[" Skill"],
        PackageType::Mcp => &[" MCP"],
        PackageType::Language => &[" Language Support", " Language"],
        PackageType::Editor => &[" Editor"],
        PackageType::Theme => &[" Theme"],
        PackageType::Localization => &[" Localization", " Language Pack"],
    };
    suffixes
        .iter()
        .find_map(|suffix| {
            display_name
                .strip_suffix(suffix)
                .map(str::trim_end)
                .filter(|prefix| !prefix.is_empty())
        })
        .unwrap_or(display_name)
        .to_owned()
}

fn package_initials(display_name: &str) -> String {
    let words = display_name
        .split(|character: char| !character.is_alphanumeric())
        .filter(|word| !word.is_empty())
        .collect::<Vec<_>>();

    if words.len() > 1 {
        return words
            .iter()
            .filter_map(|word| word.chars().next())
            .take(2)
            .flat_map(char::to_uppercase)
            .collect();
    }

    let word = words.first().copied().unwrap_or("Package");
    let mut initials = word
        .chars()
        .enumerate()
        .filter_map(|(index, character)| {
            (character.is_alphanumeric() && (index == 0 || character.is_uppercase()))
                .then_some(character)
        })
        .take(2)
        .flat_map(char::to_uppercase)
        .collect::<String>();
    if initials.is_empty() {
        initials.push('P');
    }
    initials
}

fn release_key(package_id: &str) -> String {
    package_id.replace('/', "--")
}

fn brand_icon_slug(package_id: &str) -> Option<&'static str> {
    match package_id {
        "marketplace/github" => Some("github"),
        "marketplace/linear" => Some("linear"),
        "marketplace/chrome-devtools-mcp" => Some("googlechrome"),
        "marketplace/css" => Some("css"),
        "marketplace/go" => Some("go"),
        "marketplace/json" => Some("json"),
        "marketplace/markdown" => Some("markdown"),
        "marketplace/python" => Some("python"),
        "marketplace/toml" => Some("toml"),
        "marketplace/typescript" => Some("typescript"),
        "marketplace/yaml" => Some("yaml"),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    use super::PackageCardDisplay;
    use super::card_display_name;
    use super::catalog_data_bytes;
    use super::contribution_bytes;
    use super::homepage_bytes;
    use crate::model::PackageDigest;
    use crate::model::PackageFileStats;
    use crate::model::PackageManifest;
    use crate::model::PackageSnapshot;
    use crate::model::PackageType;
    use crate::model::Submission;

    fn submission(manifest: PackageManifest) -> Submission {
        Submission {
            root: PathBuf::new(),
            manifest,
            snapshot: PackageSnapshot {
                digest: PackageDigest::new(format!("sha256:{}", "a".repeat(64))).unwrap(),
                stats: PackageFileStats {
                    file_count: 0,
                    total_bytes: 0,
                },
                consumer_metadata: BTreeMap::new(),
            },
        }
    }

    #[test]
    fn language_cards_use_the_primary_language_name() {
        let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
            "schemaVersion": 1,
            "packageType": "language",
            "source": "official",
            "id": "marketplace/css",
            "version": "1.0.0",
            "displayName": "CSS Language Support",
            "description": "CSS language metadata.",
            "license": "MIT",
            "languages": [{ "id": "css", "displayName": "CSS" }],
            "capabilities": [{ "kind": "asset", "id": "language-assets", "path": "language" }]
        }))
        .unwrap();

        assert_eq!(card_display_name(&manifest), "CSS");
    }

    #[test]
    fn card_titles_remove_redundant_package_type_suffixes() {
        assert_eq!(
            super::strip_type_suffix("Playwright CLI Skill", PackageType::Skill),
            "Playwright CLI"
        );
        assert_eq!(
            super::strip_type_suffix("Chrome DevTools MCP", PackageType::Mcp),
            "Chrome DevTools"
        );
        assert_eq!(
            super::strip_type_suffix("Aurora Theme", PackageType::Theme),
            "Aurora"
        );
        assert_eq!(
            super::strip_type_suffix("Plugin Starter", PackageType::Skill),
            "Plugin Starter"
        );
    }

    #[test]
    fn catalog_data_shows_only_the_latest_version_per_package() {
        let manifest = |version| {
            serde_json::from_value::<PackageManifest>(serde_json::json!({
                "schemaVersion": 1,
                "packageType": "plugin",
                "source": "official",
                "id": "marketplace/github",
                "version": version,
                "displayName": "GitHub",
                "description": "GitHub integration.",
                "license": "MIT",
                "capabilities": [{ "kind": "connector", "id": "github", "path": "connector.json" }]
            }))
            .unwrap()
        };
        let submissions = [submission(manifest("1.0.0")), submission(manifest("1.1.0"))];

        let data = String::from_utf8(catalog_data_bytes(&submissions, &BTreeMap::new())).unwrap();
        let packages: Vec<serde_json::Value> = serde_json::from_str(&data).unwrap();

        assert_eq!(packages.len(), 1);
        assert_eq!(packages[0]["version"], "1.1.0");
    }
    #[test]
    fn catalog_data_is_declarative_and_escapes_package_text() {
        let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
            "schemaVersion": 1,
            "packageType": "skill",
            "source": "thirdParty",
            "id": "marketplace/review",
            "version": "1.2.3",
            "displayName": "Review <script>",
            "description": "Checks changes & tests.",
            "license": "MIT",
            "capabilities": [{ "kind": "skill", "id": "review", "path": "skill" }]
        }))
        .unwrap();
        let submissions = [submission(manifest)];
        let display = BTreeMap::from([(
            "marketplace/review@1.2.3".to_owned(),
            PackageCardDisplay {
                show_download_count: false,
                external_url: Some("https://example.com/review".to_owned()),
            },
        )]);
        let data = String::from_utf8(catalog_data_bytes(&submissions, &display)).unwrap();

        assert!(data.contains(r#""displayName": "Review <script>""#));
        assert!(data.contains(r#""description": "Checks changes & tests.""#));
        assert!(data.contains(r#""iconSlug": null"#));
        assert!(data.contains(r#""iconInitials": "RS""#));
        assert!(data.contains(r#""showDownloadCount": false"#));
        assert!(data.contains(r#""externalUrl": "https://example.com/review""#));
        assert!(data.contains(r#""downloadUrl": "targets/packages/marketplace/review/1.2.3.zip""#));
        assert!(data.contains(r#""releaseTag": "package-marketplace--review-v1.2.3""#));
        assert!(data.contains(r#""releaseAsset": "1.2.3.zip""#));
        assert!(super::CATALOG_SCRIPT.contains("customElements.define('marketplace-package-card'"));
    }

    #[test]
    fn homepage_is_a_static_shell_for_the_catalog_app() {
        let page = String::from_utf8(homepage_bytes(&[])).unwrap();

        assert!(page.contains("<link rel=\"stylesheet\" href=\"catalog.css\">"));
        assert!(page.contains("<script src=\"catalog.js\"></script>"));
        assert!(page.contains("id=\"package-grid\""));
        assert!(page.contains("id=\"package-filters\""));
        assert!(page.contains("id=\"package-modal\""));
        assert!(!page.contains("{{"));
        assert!(!page.contains("catalog-data"));
        assert!(!page.contains("package-modal-close-action"));
        assert!(!page.contains("Review <script>"));
    }
    #[test]
    fn contribution_page_exposes_the_submission_review_path() {
        let page = String::from_utf8(contribution_bytes()).unwrap();

        assert!(page.contains("Schema 2"));
        assert!(page.contains("href=\"#layout\""));
        assert!(page.contains("id=\"permissions\""));
        assert!(page.contains("cargo run --locked -p marketplace-tool -- validate ."));
        assert!(page.contains("github.com/chogng/extensions/compare"));
        assert!(!page.contains("信任元数据"));
    }

    #[test]
    fn package_initials_handles_words_and_camel_case_names() {
        assert_eq!(super::package_initials("GitHub"), "GH");
        assert_eq!(super::package_initials("TypeScript"), "TS");
        assert_eq!(super::package_initials("Code review"), "CR");
        assert_eq!(super::package_initials("Linear"), "L");
    }
}
