use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use serde::Serialize;

use crate::model::Description;
use crate::model::PackageType;
use crate::model::Submission;
use crate::model::UiTarget;

pub(crate) const CATALOG_DATA_FILE: &str = "catalog-data.json";
const HOMEPAGE_TEMPLATE: &str = include_str!("../../../site/index.html");
pub(crate) const CATALOG_SCRIPT: &str = "catalog.js";
pub(crate) const STATIC_FILES: &[(&str, &str)] = &[
    ("index.html", HOMEPAGE_TEMPLATE),
    ("docs.css", include_str!("../../../site/docs.css")),
    ("docs.js", include_str!("../../../site/docs.js")),
    ("catalog.css", include_str!("../../../site/catalog.css")),
];

pub(crate) fn write_docs(output_root: &Path) -> Result<(), String> {
    for (name, contents) in crate::docs::pages()? {
        let path = output_root.join(name);
        fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
        fs::write(&path, contents).map_err(|e| format!("{}: {e}", path.display()))?;
    }
    Ok(())
}

pub(crate) fn catalog_script(repository_root: &Path) -> Result<Vec<u8>, String> {
    let path = repository_root.join("site").join(CATALOG_SCRIPT);
    crate::validate::read_regular(&path, u64::MAX)
        .map_err(|e| format!("{e}. Run npm ci and npm run build:web first"))
}

pub(crate) fn write_homepage(
    submissions: &[Submission],
    output_root: &Path,
    script: &[u8],
) -> Result<(), String> {
    fs::write(output_root.join(CATALOG_SCRIPT), script)
        .map_err(|e| format!("cannot write {CATALOG_SCRIPT}: {e}"))?;
    write_docs(output_root)?;
    let data = catalog_data_bytes(submissions);
    for &(name, contents) in STATIC_FILES {
        let path = output_root.join(name);
        let parent = path.parent().expect("site file has a parent");
        fs::create_dir_all(parent)
            .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
        fs::write(&path, contents)
            .map_err(|error| format!("{} cannot be written: {error}", path.display()))?;
    }
    fs::write(output_root.join(CATALOG_DATA_FILE), data)
        .map_err(|error| format!("Marketplace catalog data cannot be written: {error}"))
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct CatalogPackage<'a> {
    package_reference: String,
    id: String,
    version: String,
    package_type: String,
    asset_types: Vec<PackageType>,
    source: String,
    display_name: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    developer: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    updated_at: Option<&'a str>,
    description: &'a Description,
    #[serde(skip_serializing_if = "Option::is_none")]
    overview: Option<&'a BTreeMap<String, String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    ui_targets: Option<Vec<UiTarget>>,
    capability_count: usize,
    capability_summary: String,
    language_count: usize,
    icon_url: Option<String>,
    icon_initials: String,
    download_url: String,
    release_tag: String,
    release_asset: String,
    show_download_count: bool,
    external_url: Option<String>,
    search_text: String,
}

pub(crate) fn catalog_data_bytes(submissions: &[Submission]) -> Vec<u8> {
    let packages = latest_submissions(submissions)
        .into_iter()
        .map(catalog_package)
        .collect::<Vec<_>>();
    serde_json::to_vec_pretty(&packages).expect("catalog package data is serializable")
}

fn latest_submissions(submissions: &[Submission]) -> Vec<&Submission> {
    // Validation sorts by ID and semantic version. A revoked release can still be archived.
    submissions
        .chunk_by(|a, b| a.manifest.id == b.manifest.id)
        .filter_map(|versions| {
            versions
                .iter()
                .rfind(|release| !release.revoked && !release.unlisted)
        })
        .collect()
}

fn catalog_package(submission: &Submission) -> CatalogPackage<'_> {
    let manifest = &submission.manifest;
    let description = match &manifest.description {
        Description::Plain(text) => text.clone(),
        Description::Localized(texts) => texts
            .values()
            .map(String::as_str)
            .collect::<Vec<_>>()
            .join(" "),
    };
    let package_type = manifest.package_type.to_string();
    let asset_types: Vec<_> = manifest
        .capabilities
        .iter()
        .filter_map(|c| c.asset_type())
        .collect();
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
        .map(|capability| {
            format!(
                "{} {} {}",
                capability.kind,
                capability.id,
                capability
                    .asset_type()
                    .map(|kind| kind.to_string())
                    .unwrap_or_default()
            )
        })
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
    let mut search_text = format!(
        "{} {} {} {} {} {} {}",
        manifest.display_name,
        description,
        package_id,
        package_type,
        source,
        capability_search,
        language_search,
    );
    if let Some(upstream) = &manifest.upstream {
        search_text.push(' ');
        search_text.push_str(&upstream.name);
    }
    let release_key = release_key(&package_id);
    let release_tag = format!("package-{release_key}-v{}", manifest.version);

    CatalogPackage {
        package_reference,
        id: package_id.clone(),
        version: manifest.version.to_string(),
        package_type,
        asset_types,
        source,
        display_name: display_name.clone(),
        developer: manifest.developer.as_deref(),
        updated_at: manifest.updated_at.as_deref(),
        description: &manifest.description,
        overview: manifest.overview.as_ref(),
        ui_targets: manifest.ui_targets.clone(),
        capability_count: manifest.capabilities.len(),
        capability_summary,
        language_count: manifest.languages.len(),
        icon_url: manifest
            .icon_target()
            .map(|(_, name)| format!("targets/{name}")),
        icon_initials: package_initials(&display_name),
        download_url: format!("targets/{}", manifest.package_target()),
        release_tag,
        release_asset: format!("{}.zip", manifest.version),
        show_download_count: manifest.show_download_count.unwrap_or(true),
        external_url: manifest.homepage.clone(),
        search_text: search_text.to_lowercase(),
    }
}

fn card_display_name(manifest: &crate::model::PackageManifest) -> String {
    let mut assets = manifest.capabilities.iter().filter_map(|c| c.asset_type());
    let category = match (assets.next(), assets.next()) {
        (Some(kind), None)
            if manifest.capabilities.iter().all(|c| {
                matches!(
                    c.kind,
                    crate::model::CapabilityKind::Asset | crate::model::CapabilityKind::Executable
                )
            }) =>
        {
            kind
        }
        _ => manifest.package_type,
    };
    let display_name = if category == PackageType::Language {
        manifest
            .languages
            .first()
            .map(|language| language.display_name.as_str())
            .unwrap_or(&manifest.display_name)
    } else {
        &manifest.display_name
    };
    strip_type_suffix(display_name, category)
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

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    use super::card_display_name;
    use super::catalog_data_bytes;
    use crate::model::PackageDigest;
    use crate::model::PackageFileStats;
    use crate::model::PackageManifest;
    use crate::model::PackageSnapshot;
    use crate::model::PackageType;
    use crate::model::Submission;

    fn submission(manifest: PackageManifest) -> Submission {
        Submission {
            root: PathBuf::new(),
            revoked: false,
            unlisted: false,
            recommendation_rank: None,
            manifest,
            snapshot: PackageSnapshot {
                mcp_previews: Default::default(),
                mcp_downloads: Vec::new(),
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
                "license": "LicenseRef-Legacy",
                "capabilities": [{ "kind": "connector", "id": "github", "path": "connector.json" }]
            }))
            .unwrap()
        };
        let mut submissions = [submission(manifest("1.0.0")), submission(manifest("1.1.0"))];

        let packages: Vec<serde_json::Value> =
            serde_json::from_slice(&catalog_data_bytes(&submissions)).unwrap();
        assert_eq!(packages[0]["description"], "GitHub integration.");
        assert!(packages[0].get("license").is_none());
        assert!(
            !packages[0]["searchText"]
                .as_str()
                .unwrap()
                .contains("licenseref-legacy")
        );
        assert_eq!(packages[0]["showDownloadCount"], true);
        assert!(packages[0]["externalUrl"].is_null());
        assert!(packages[0].get("overview").is_none());
        assert_eq!(packages.len(), 1);
        assert_eq!(packages[0]["version"], "1.1.0");

        submissions[1].revoked = true;
        let fallback = super::latest_submissions(&submissions);
        assert_eq!(fallback.len(), 1);
        assert_eq!(fallback[0].manifest.version.to_string(), "1.0.0");
        submissions[0].revoked = true;
        assert!(super::latest_submissions(&submissions).is_empty());
    }

    #[test]
    fn revocation_restores_the_previous_versions_copy_and_display_options() {
        let current: PackageManifest = crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/plugin/package/plugin.json"),
        )
        .unwrap();
        let legacy = PackageManifest {
            version: crate::model::PackageVersion::new("0.0.1").unwrap(),
            description: crate::model::Description::Plain("Original summary.".into()),
            mcp_previews: Default::default(),
            overview: None,
            homepage: None,
            show_download_count: Some(false),
            ..current.clone()
        };
        let mut submissions = [submission(legacy), submission(current)];
        let mut copy = crate::translations::extract(&submissions);
        for fields in copy.values_mut() {
            fields
                .get_mut("summary")
                .unwrap()
                .insert("zh-CN".into(), "跟踪任务".into());
            fields
                .get_mut("description")
                .unwrap()
                .insert("zh-CN".into(), "连接账号并查询任务。".into());
        }
        crate::translations::apply(&mut submissions, &copy).unwrap();
        let cards = |versions: &[Submission]| -> Vec<serde_json::Value> {
            serde_json::from_slice(&catalog_data_bytes(versions)).unwrap()
        };
        let latest = &cards(&submissions)[0];
        let search = latest["searchText"].as_str().unwrap();
        for locale in ["en", "zh-CN"] {
            assert!(
                search.contains(
                    &latest["description"][locale]
                        .as_str()
                        .unwrap()
                        .to_lowercase()
                )
            );
            assert!(latest["overview"][locale].is_string());
        }
        submissions[1].revoked = true;
        let fallback = &cards(&submissions)[0];
        assert_eq!(fallback["description"], "Original summary.");
        assert!(fallback.get("overview").is_none());
        assert!(fallback["externalUrl"].is_null());
        assert_eq!(fallback["showDownloadCount"], false);
    }

    #[test]
    fn catalog_search_includes_the_upstream_mcp_name() {
        let mut manifest: PackageManifest = crate::validate::read_manifest(
            &std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../templates/plugin/package/plugin.json"),
        )
        .unwrap();
        manifest.upstream = Some(
            serde_json::from_value(serde_json::json!({
                "registry": "officialMcp",
                "name": "io.example/RemoteTools",
                "version": "1.0.0",
                "recordUrl": "https://registry.modelcontextprotocol.io/example"
            }))
            .unwrap(),
        );
        manifest.validate().unwrap();
        let submission = submission(manifest);
        let card = super::catalog_package(&submission);
        assert!(card.search_text.contains("io.example/remotetools"));
    }

    #[test]
    fn catalog_data_is_declarative_and_escapes_package_text() {
        let manifest: PackageManifest = serde_json::from_value(serde_json::json!({
            "schemaVersion": 2,
            "packageType": "skill",
            "showDownloadCount": false,
            "homepage": "https://example.com/review",
            "source": "thirdParty",
            "id": "marketplace/review",
            "version": "1.2.3",
            "displayName": "Review <script>",
            "description": "Checks changes & tests.",
            "capabilities": [{ "kind": "skill", "id": "review", "path": "skill" }]
        }))
        .unwrap();
        manifest.validate().unwrap();
        let data = String::from_utf8(catalog_data_bytes(&[submission(manifest)])).unwrap();

        assert!(data.contains(r#""displayName": "Review <script>""#));
        assert!(data.contains(r#""description": "Checks changes & tests.""#));
        assert!(data.contains(r#""iconUrl": null"#));
        assert!(data.contains(r#""iconInitials": "RS""#));
        assert!(data.contains(r#""showDownloadCount": false"#));
        assert!(data.contains(r#""externalUrl": "https://example.com/review""#));
        assert!(data.contains(r#""downloadUrl": "targets/packages/marketplace/review/1.2.3.zip""#));
        assert!(data.contains(r#""releaseTag": "package-marketplace--review-v1.2.3""#));
        assert!(data.contains(r#""releaseAsset": "1.2.3.zip""#));
        assert!(
            include_str!("../../../site/catalog.ts")
                .contains("customElements.define('marketplace-package-card'")
        );
    }

    #[test]
    fn catalog_script_is_loaded_from_the_web_build() {
        let root = tempfile::tempdir().unwrap();
        let load = || super::catalog_script(root.path());
        assert!(load().unwrap_err().contains("npm run build:web"));
        std::fs::create_dir(root.path().join("site")).unwrap();
        let path = root.path().join("site/catalog.js");
        for bytes in ["initial", "rebuilt"] {
            std::fs::write(&path, bytes).unwrap();
            assert_eq!(load().unwrap(), bytes.as_bytes());
        }
    }

    #[test]
    fn homepage_is_a_static_shell_for_the_catalog_app() {
        let page = super::HOMEPAGE_TEMPLATE;
        assert!(page.contains("href=\"docs/plugin/\""));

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
    fn package_initials_handles_words_and_camel_case_names() {
        assert_eq!(super::package_initials("GitHub"), "GH");
        assert_eq!(super::package_initials("TypeScript"), "TS");
        assert_eq!(super::package_initials("Code review"), "CR");
        assert_eq!(super::package_initials("Linear"), "L");
    }
}
