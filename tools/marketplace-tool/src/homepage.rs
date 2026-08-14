use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fmt::Write as _;
use std::fs;
use std::path::Path;

use serde::Deserialize;
use url::Url;

use crate::model::PackageType;
use crate::validate::Submission;

pub(crate) const HOMEPAGE_FILE: &str = "index.html";
pub(crate) const CONTRIBUTION_PAGE_FILE: &str = "contributeschema/index.html";
const DISPLAY_CONFIG_PATH: &str = "site/catalog-display.json";

const PACKAGE_TYPES: [(PackageType, &str); 5] = [
    (PackageType::Plugin, "Plugins"),
    (PackageType::Skill, "Skills"),
    (PackageType::Mcp, "MCP servers"),
    (PackageType::Language, "Languages"),
    (PackageType::Theme, "Themes"),
];

pub(crate) fn write_homepage(
    submissions: &[Submission],
    repository_root: &Path,
    distribution_root: &Path,
) -> Result<(), String> {
    let path = distribution_root.join(HOMEPAGE_FILE);
    fs::write(
        &path,
        homepage_bytes_from_repository(submissions, repository_root)?,
    )
    .map_err(|error| format!("{} cannot be written: {error}", path.display()))?;

    let contribution_path = distribution_root.join(CONTRIBUTION_PAGE_FILE);
    if let Some(parent) = contribution_path.parent() {
        fs::create_dir_all(parent)
            .map_err(|error| format!("{} cannot be created: {error}", parent.display()))?;
    }
    fs::write(&contribution_path, contribution_bytes())
        .map_err(|error| format!("{} cannot be written: {error}", contribution_path.display()))
}

#[cfg(test)]
pub(crate) fn homepage_bytes(submissions: &[Submission]) -> Vec<u8> {
    homepage_bytes_with_display(submissions, &BTreeMap::new())
}

pub(crate) fn contribution_bytes() -> Vec<u8> {
    CONTRIBUTION_PAGE_TEMPLATE.as_bytes().to_vec()
}

pub(crate) fn homepage_bytes_from_repository(
    submissions: &[Submission],
    repository_root: &Path,
) -> Result<Vec<u8>, String> {
    let display = read_display_config(repository_root, submissions)?;
    Ok(homepage_bytes_with_display(submissions, &display))
}

pub(crate) fn validate_display_config(
    submissions: &[Submission],
    repository_root: &Path,
) -> Result<(), String> {
    read_display_config(repository_root, submissions)?;
    println!(
        "validated presentation controls for {} package card(s)",
        submissions.len()
    );
    Ok(())
}

fn homepage_bytes_with_display(
    submissions: &[Submission],
    display: &BTreeMap<String, PackageCardDisplay>,
) -> Vec<u8> {
    let filters = package_filters(submissions);
    let cards = package_cards(submissions, display);
    let official_count = submissions
        .iter()
        .filter(|submission| submission.manifest.source.to_string() == "official")
        .count();
    let page = HOMEPAGE_TEMPLATE
        .replace("{{PACKAGE_COUNT}}", &submissions.len().to_string())
        .replace("{{OFFICIAL_COUNT}}", &official_count.to_string())
        .replace("{{PACKAGE_FILTERS}}", &filters)
        .replace("{{PACKAGE_CARDS}}", &cards);
    page.into_bytes()
}

#[derive(Clone, Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct PackageCardDisplay {
    show_download_count: bool,
    #[serde(default)]
    external_url: Option<String>,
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

fn package_filters(submissions: &[Submission]) -> String {
    let mut filters = format!(
        "<button class=\"filter is-active\" type=\"button\" data-filter=\"all\" aria-pressed=\"true\"><span class=\"filter-label\" data-i18n=\"filterAll\">All</span><span class=\"filter-count\">{}</span></button>",
        submissions.len()
    );
    for (package_type, label) in PACKAGE_TYPES {
        let count = submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == package_type)
            .count();
        write!(
            filters,
            "<button class=\"filter\" type=\"button\" data-filter=\"{package_type}\" aria-pressed=\"false\"><span class=\"filter-label\" data-i18n=\"filter-{package_type}\">{label}</span><span class=\"filter-count\">{count}</span></button>"
        )
        .expect("writing to a String cannot fail");
    }
    filters
}

fn package_cards(
    submissions: &[Submission],
    display: &BTreeMap<String, PackageCardDisplay>,
) -> String {
    let mut cards = String::new();
    for submission in submissions {
        let manifest = &submission.manifest;
        let package_type = manifest.package_type.to_string();
        let type_label = type_label(manifest.package_type);
        let source = manifest.source.to_string();
        let source_label = if source == "official" {
            "Official"
        } else {
            "Third party"
        };
        let card_display_name = card_display_name(manifest);
        let initials = package_initials(card_display_name);
        let icon = package_icon(&manifest.id.to_string(), &package_type, &initials);
        let release_key = release_key(&manifest.id.to_string());
        let release_tag = format!("package-{release_key}-v{}", manifest.version);
        let release_asset = format!("{}.zip", manifest.version);
        let package_reference = format!("{}@{}", manifest.id, manifest.version);
        let download_count_hidden = if display
            .get(&package_reference)
            .is_some_and(|card| !card.show_download_count)
        {
            " hidden"
        } else {
            ""
        };
        let external_url = display
            .get(&package_reference)
            .and_then(|card| card.external_url.as_deref());
        let source_badge = match (source.as_str(), external_url) {
            ("thirdParty", Some(external_url)) => format!(
                "<a class=\"source-badge source-link\" href=\"{}\" target=\"_blank\" rel=\"noopener noreferrer\" data-i18n=\"source-thirdParty\">{source_label}</a>",
                escape_html(external_url)
            ),
            _ => format!(
                "<span class=\"source-badge\" data-i18n=\"source-{source}\">{source_label}</span>"
            ),
        };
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
        let language_summary = if manifest.languages.is_empty() {
            String::new()
        } else {
            format!(
                "<span data-language-count=\"{}\">{} language{}</span>",
                manifest.languages.len(),
                manifest.languages.len(),
                if manifest.languages.len() == 1 {
                    ""
                } else {
                    "s"
                }
            )
        };
        let search_text = format!(
            "{} {} {} {} {} {} {} {}",
            manifest.display_name,
            manifest.description,
            manifest.id,
            package_type,
            source,
            manifest.license,
            capability_search,
            language_search,
        )
        .to_lowercase();
        write!(
            cards,
            r#"<article class="package-card" data-package data-package-id="{id}" data-package-description="{description}" data-package-version="{version}" data-package-capabilities="{capability_summary}" data-type="{package_type}" data-source="{source}" data-search="{search_text}" data-release-tag="{release_tag}" data-release-asset="{release_asset}">
  <div class="card-main" data-open-package role="button" tabindex="0" aria-haspopup="dialog" aria-expanded="false" aria-controls="package-modal" aria-label="View package details" data-i18n-aria="openPackage">
    <div class="card-topline">
      <span class="type-badge type-{package_type}" data-i18n="type-{package_type}">{type_label}</span>
      {source_badge}
    </div>
    <div class="package-identity">
      {icon}
      <div class="identity-copy">
        <div class="card-heading">
          <h2>{display_name}</h2>
        </div>
      </div>
    </div>
    <div class="package-facts">
      <span data-capability-count="{capability_count}">{capability_count} capabilit{capability_suffix}</span>
      {language_summary}
      <span class="package-license">{license}</span>
      <span class="download-count" data-download-count{download_count_hidden}>— downloads</span>
    </div>
  </div>
  <div class="card-actions">
    <a class="download" data-download-link href="targets/packages/{id}/{version}.zip"><span data-i18n="downloadZip">Download .zip</span> <span aria-hidden="true">↓</span></a>
    <button class="reset-count" type="button" data-reset-download data-reset-ref="{package_reference}"{download_count_hidden} data-i18n="resetCount">Reset count ↗</button>
  </div>
</article>
"#,
            search_text = escape_html(&search_text),
            display_name = escape_html(card_display_name),
            version = manifest.version,
            id = manifest.id,
            description = escape_html(&manifest.description),
            capability_count = manifest.capabilities.len(),
            capability_suffix = if manifest.capabilities.len() == 1 {
                "y"
            } else {
                "ies"
            },
            capability_summary = escape_html(&capability_summary),
            license = escape_html(&manifest.license),
            package_reference = escape_html(&package_reference),
            source_badge = source_badge,
        )
        .expect("writing to a String cannot fail");
    }
    cards
}

fn type_label(package_type: PackageType) -> &'static str {
    match package_type {
        PackageType::Plugin => "Plugin",
        PackageType::Skill => "Skill",
        PackageType::Mcp => "MCP",
        PackageType::Language => "Language",
        PackageType::Theme => "Theme",
    }
}

fn card_display_name(manifest: &crate::model::PackageManifest) -> &str {
    if manifest.package_type == PackageType::Language {
        manifest
            .languages
            .first()
            .map(|language| language.display_name.as_str())
            .unwrap_or(&manifest.display_name)
    } else {
        &manifest.display_name
    }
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

fn package_icon(package_id: &str, package_type: &str, initials: &str) -> String {
    let initials = escape_html(initials);
    if let Some(slug) = brand_icon_slug(package_id) {
        format!(
            r#"<span class="package-icon has-brand icon-{package_type}" aria-hidden="true">
      <span class="icon-fallback">{initials}</span>
      <img class="brand-logo" src="https://cdn.jsdelivr.net/npm/simple-icons@16.21.0/icons/{slug}.svg" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.parentElement.classList.remove('has-brand');this.remove()">
      <i></i>
    </span>"#
        )
    } else {
        format!(
            r#"<span class="package-icon icon-{package_type}" aria-hidden="true">
      <span class="icon-fallback">{initials}</span>
      <i></i>
    </span>"#
        )
    }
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

fn escape_html(value: &str) -> String {
    let mut escaped = String::with_capacity(value.len());
    for character in value.chars() {
        match character {
            '&' => escaped.push_str("&amp;"),
            '<' => escaped.push_str("&lt;"),
            '>' => escaped.push_str("&gt;"),
            '"' => escaped.push_str("&quot;"),
            '\'' => escaped.push_str("&#39;"),
            _ => escaped.push(character),
        }
    }
    escaped
}

const HOMEPAGE_TEMPLATE: &str = r##"<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Browse signed Plugins, Skills, MCP servers, Languages, and Themes published by the Marketplace.">
  <meta name="color-scheme" content="light dark">
  <title>Marketplace — signed packages for compatible hosts</title>
  <script>
    (() => {
      try {
        const theme = localStorage.getItem('marketplace-theme');
        if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
        const language = localStorage.getItem('marketplace-language');
        document.documentElement.lang = language || (navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en');
      } catch (_) {}
    })();
  </script>
  <style>
    :root {
      --paper: #f2f0e8;
      --surface: #fbfaf5;
      --ink: #13271f;
      --muted: #68736d;
      --secondary: #52615a;
      --subtle: #829088;
      --faint: #8b948f;
      --line: #d6d8ce;
      --soft-line: rgba(19, 39, 31, 0.16);
      --action-line: #e1e2d9;
      --card: rgba(251, 250, 245, 0.86);
      --filter-surface: rgba(251, 250, 245, 0.7);
      --body-top: #f7f5ee;
      --body-accent: rgba(217, 111, 50, 0.14);
      --green: #0c6040;
      --green-dark: #08452f;
      --orange: #d96f32;
      --blue: #3c6f91;
      --purple: #765987;
      --gold: #a27618;
      --shadow: 0 14px 36px rgba(27, 48, 38, 0.08);
    }

    :root[data-theme="dark"] {
      --paper: #101713;
      --surface: #17211b;
      --ink: #edf4ef;
      --muted: #a6b1aa;
      --secondary: #bdc8c1;
      --subtle: #94a199;
      --faint: #8d9a92;
      --line: #35423a;
      --soft-line: rgba(226, 239, 231, 0.16);
      --action-line: #344139;
      --card: rgba(22, 31, 26, 0.9);
      --filter-surface: rgba(22, 31, 26, 0.78);
      --body-top: #0d120f;
      --body-accent: rgba(217, 111, 50, 0.1);
      --green: #6bd3a1;
      --green-dark: #176a48;
      --orange: #f19158;
      --blue: #78afd1;
      --purple: #b597c5;
      --gold: #d4ad57;
      --shadow: 0 16px 40px rgba(0, 0, 0, 0.28);
      color-scheme: dark;
    }

    @media (prefers-color-scheme: dark) {
      :root:not([data-theme]) {
        --paper: #101713;
        --surface: #17211b;
        --ink: #edf4ef;
        --muted: #a6b1aa;
        --secondary: #bdc8c1;
        --subtle: #94a199;
        --faint: #8d9a92;
        --line: #35423a;
        --soft-line: rgba(226, 239, 231, 0.16);
        --action-line: #344139;
        --card: rgba(22, 31, 26, 0.9);
        --filter-surface: rgba(22, 31, 26, 0.78);
        --body-top: #0d120f;
        --body-accent: rgba(217, 111, 50, 0.1);
        --green: #6bd3a1;
        --green-dark: #176a48;
        --orange: #f19158;
        --blue: #78afd1;
        --purple: #b597c5;
        --gold: #d4ad57;
        --shadow: 0 16px 40px rgba(0, 0, 0, 0.28);
        color-scheme: dark;
      }
    }

    * { box-sizing: border-box; }

    html { scroll-behavior: smooth; }

    body {
      margin: 0;
      color: var(--ink);
      background:
        radial-gradient(circle at 88% 3%, var(--body-accent), transparent 24rem),
        linear-gradient(180deg, var(--body-top) 0, var(--paper) 32rem);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      -webkit-font-smoothing: antialiased;
    }

    a { color: inherit; }

    button, input, select { font: inherit; }

    .shell {
      width: min(1180px, calc(100% - 40px));
      margin-inline: auto;
    }

    .site-nav {
      display: flex;
      align-items: center;
      justify-content: space-between;
      min-height: 72px;
      border-bottom: 1px solid var(--soft-line);
    }

    .wordmark {
      display: inline-flex;
      align-items: center;
      gap: 11px;
      font-size: 15px;
      font-weight: 760;
      letter-spacing: -0.01em;
      text-decoration: none;
    }

    .mark {
      position: relative;
      width: 25px;
      height: 25px;
      border: 2px solid var(--ink);
      border-radius: 7px;
      transform: rotate(8deg);
    }

    .mark::after {
      content: "";
      position: absolute;
      inset: 5px;
      border-radius: 3px;
      background: var(--orange);
    }

    .nav-links { display: flex; align-items: center; gap: 24px; }

    .nav-links a {
      color: var(--muted);
      font-size: 14px;
      font-weight: 650;
      text-decoration: none;
    }

    .nav-links a:hover { color: var(--ink); }

    .nav-links .nav-contribute {
      padding: 8px 12px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--surface);
    }

    .nav-links .nav-contribute:hover {
      border-color: var(--green);
      text-decoration: none;
    }

    .hero {
      display: grid;
      grid-template-columns: minmax(0, 1.45fr) minmax(250px, 0.55fr);
      gap: 72px;
      padding: 92px 0 70px;
      align-items: end;
    }

    .eyebrow {
      display: flex;
      align-items: center;
      gap: 9px;
      margin: 0 0 20px;
      color: var(--green);
      font-size: 12px;
      font-weight: 800;
      letter-spacing: 0.14em;
      text-transform: uppercase;
    }

    .live-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #1d9b63;
      box-shadow: 0 0 0 5px rgba(29, 155, 99, 0.12);
    }

    h1 {
      max-width: 800px;
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: clamp(52px, 7.3vw, 94px);
      font-weight: 500;
      letter-spacing: -0.065em;
      line-height: 0.92;
    }

    .hero-copy {
      max-width: 710px;
      margin: 30px 0 0;
      color: var(--secondary);
      font-size: clamp(17px, 2vw, 21px);
      line-height: 1.55;
    }

    .registry-note {
      position: relative;
      padding: 26px;
      overflow: hidden;
      border: 1px solid rgba(12, 96, 64, 0.18);
      border-radius: 22px;
      background: var(--card);
      box-shadow: var(--shadow);
    }

    .registry-note::after {
      content: "";
      position: absolute;
      right: -46px;
      bottom: -58px;
      width: 150px;
      height: 150px;
      border: 24px solid rgba(217, 111, 50, 0.12);
      border-radius: 50%;
    }

    .registry-note strong {
      display: block;
      margin-bottom: 7px;
      font-family: Georgia, "Times New Roman", serif;
      font-size: 42px;
      font-weight: 500;
      line-height: 1;
    }

    .registry-note span {
      display: block;
      max-width: 190px;
      color: var(--muted);
      font-size: 14px;
      line-height: 1.45;
    }

    .registry-note .secondary-stat {
      margin-top: 22px;
      padding-top: 18px;
      border-top: 1px solid var(--line);
    }

    .secondary-stat b { color: var(--green); }

    .catalog-section { padding-bottom: 100px; }

    .catalog-heading {
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 30px;
      padding: 32px 0 26px;
      border-top: 1px solid var(--soft-line);
    }

    .catalog-heading h2 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: clamp(34px, 4vw, 50px);
      font-weight: 500;
      letter-spacing: -0.04em;
    }

    .result-count { color: var(--muted); font-size: 14px; }

    .controls {
      display: grid;
      grid-template-columns: minmax(260px, 1fr) auto;
      gap: 14px;
      margin-bottom: 16px;
    }

    .search-wrap { position: relative; }

    .search-wrap::before {
      content: "⌕";
      position: absolute;
      left: 17px;
      top: 50%;
      color: var(--muted);
      font-size: 25px;
      transform: translateY(-54%) rotate(-20deg);
      pointer-events: none;
    }

    .search-input, .source-select {
      width: 100%;
      height: 52px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 13px;
      background: var(--surface);
      outline: none;
    }

    .search-input { padding: 0 18px 0 49px; }

    .source-select { min-width: 156px; padding: 0 40px 0 15px; }

    .search-input:focus, .source-select:focus {
      border-color: var(--green);
      box-shadow: 0 0 0 4px rgba(12, 96, 64, 0.1);
    }

    .filters {
      display: flex;
      gap: 8px;
      padding-bottom: 28px;
      overflow-x: auto;
      scrollbar-width: thin;
    }

    .filter {
      flex: 0 0 auto;
      padding: 9px 12px;
      color: var(--secondary);
      border: 1px solid var(--line);
      border-radius: 999px;
      background: var(--filter-surface);
      cursor: pointer;
    }

    .filter-label { color: inherit; }
    .filter-count { margin-left: 4px; color: var(--subtle); }

    .filter:hover, .filter:focus-visible { border-color: var(--green); }

    .filter.is-active {
      color: #fff;
      border-color: var(--green-dark);
      background: var(--green-dark);
    }

    .filter.is-active span { color: rgba(255, 255, 255, 0.68); }

    .package-grid {
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 10px;
    }

    .package-card {
      display: flex;
      min-height: 220px;
      padding: 12px;
      flex-direction: column;
      border: 1px solid var(--line);
      border-radius: 14px;
      background: var(--card);
      transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    }

    .package-card:hover {
      border-color: rgba(12, 96, 64, 0.38);
      box-shadow: var(--shadow);
      transform: translateY(-3px);
    }

    .package-card[hidden] { display: none; }

    .card-main {
      display: flex;
      min-height: 0;
      flex: 1;
      flex-direction: column;
      border-radius: 12px;
      cursor: pointer;
      outline: none;
    }

    .card-main:hover .card-heading h2 { color: var(--green); }

    .card-main:focus-visible {
      outline: 2px solid var(--green);
      outline-offset: 6px;
    }

    .card-topline, .package-identity, .card-heading, .package-facts, .card-actions {
      display: flex;
      align-items: center;
    }

    .card-topline { justify-content: space-between; gap: 6px; }

    .type-badge, .source-badge {
      font-size: 9px;
      font-weight: 800;
      letter-spacing: 0.05em;
      text-transform: uppercase;
    }

    .type-badge {
      padding: 4px 6px;
      border-radius: 6px;
      color: var(--green);
      background: rgba(12, 96, 64, 0.09);
    }

    .type-language { color: var(--blue); background: rgba(60, 111, 145, 0.1); }
    .type-mcp { color: var(--purple); background: rgba(118, 89, 135, 0.1); }
    .type-theme { color: var(--orange); background: rgba(217, 111, 50, 0.1); }
    .type-skill { color: var(--gold); background: rgba(162, 118, 24, 0.1); }

    .source-badge { color: var(--subtle); }

    .package-identity {
      align-items: center;
      gap: 8px;
      margin-top: 12px;
      flex-direction: column;
    }

    .package-icon {
      position: relative;
      display: grid;
      width: 44px;
      height: 44px;
      flex: 0 0 44px;
      place-items: center;
      overflow: hidden;
      color: #fff;
      border: 1px solid rgba(255, 255, 255, 0.42);
      border-radius: 12px;
      background: linear-gradient(145deg, #197a55, var(--green-dark));
      box-shadow: 0 8px 18px rgba(12, 96, 64, 0.17), inset 0 1px 0 rgba(255, 255, 255, 0.22);
      font-size: 15px;
      font-weight: 850;
      letter-spacing: -0.04em;
      isolation: isolate;
    }

    .package-icon::before {
      content: "";
      position: absolute;
      width: 28px;
      height: 28px;
      right: -10px;
      top: -11px;
      border: 7px solid rgba(255, 255, 255, 0.16);
      border-radius: 50%;
      z-index: -1;
    }

    .package-icon i {
      position: absolute;
      width: 9px;
      height: 9px;
      right: 5px;
      bottom: 5px;
      border: 2px solid rgba(255, 255, 255, 0.78);
      border-radius: 4px;
      transform: rotate(8deg);
    }

    .package-icon.has-brand {
      border-color: rgba(19, 39, 31, 0.12);
      background: rgba(255, 255, 255, 0.88);
      box-shadow: 0 8px 18px rgba(27, 48, 38, 0.1), inset 0 1px 0 #fff;
    }

    .package-icon.has-brand::before, .package-icon.has-brand i,
    .package-icon.has-brand .icon-fallback { display: none; }

    .brand-logo {
      position: relative;
      width: 26px;
      height: 26px;
      object-fit: contain;
      z-index: 1;
    }

    .icon-skill {
      background: linear-gradient(145deg, #c18d25, #75500b);
      box-shadow: 0 8px 18px rgba(162, 118, 24, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    }

    .icon-mcp {
      background: linear-gradient(145deg, #9877ab, #563c68);
      box-shadow: 0 8px 18px rgba(118, 89, 135, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    }

    .icon-language {
      background: linear-gradient(145deg, #5791b6, #28526f);
      box-shadow: 0 8px 18px rgba(60, 111, 145, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    }

    .icon-theme {
      background: linear-gradient(145deg, #ed8b50, #a4471e);
      box-shadow: 0 8px 18px rgba(217, 111, 50, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    }

    .identity-copy { width: 100%; min-width: 0; text-align: center; }

    .card-heading {
      justify-content: center;
      align-items: baseline;
      gap: 6px;
    }

    .card-heading h2 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: 19px;
      font-weight: 500;
      letter-spacing: -0.03em;
      line-height: 1.08;
      overflow-wrap: anywhere;
    }

    .package-facts {
      gap: 4px;
      flex-wrap: wrap;
      margin-top: auto;
    }

    .package-facts span {
      color: var(--muted);
      font-size: 9px;
    }

    .package-facts span + span::before {
      content: "·";
      margin-right: 4px;
      color: var(--subtle);
    }

    .download-count[data-state="ready"] { color: var(--green); }

    .card-actions {
      gap: 7px;
      flex-wrap: wrap;
      padding-top: 10px;
      border-top: 1px solid var(--action-line);
    }

    .card-actions :is(a, button) {
      font-size: 10px;
      font-weight: 750;
      text-decoration: none;
    }

    .download { color: var(--green); }
    .download span { margin-left: 3px; }
    .source-link {
      color: var(--blue);
      text-decoration: underline;
      text-underline-offset: 2px;
    }
    .source-link:hover { color: var(--green); }
    .reset-count {
      padding: 0;
      color: var(--subtle);
      border: 0;
      background: transparent;
      cursor: pointer;
    }
    .card-actions :is(a, button):hover { text-decoration: underline; text-underline-offset: 3px; }

    .package-modal {
      width: min(620px, calc(100% - 24px));
      max-width: none;
      padding: 0;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 24px;
      background: var(--surface);
      box-shadow: 0 28px 90px rgba(27, 48, 38, 0.24);
    }

    .package-modal::backdrop {
      background: rgba(19, 39, 31, 0.42);
      backdrop-filter: blur(5px);
    }

    .package-modal[open] {
      animation: modal-in 160ms ease-out;
    }

    @keyframes modal-in {
      from { opacity: 0; transform: translateY(10px) scale(0.98); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }

    .package-modal-panel {
      position: relative;
      padding: 32px;
    }

    .modal-close {
      position: absolute;
      top: 20px;
      right: 22px;
      display: grid;
      width: 34px;
      height: 34px;
      place-items: center;
      color: var(--muted);
      border: 1px solid var(--line);
      border-radius: 50%;
      background: var(--filter-surface);
      cursor: pointer;
      font-size: 22px;
      line-height: 1;
    }

    .modal-close:hover, .modal-close:focus-visible {
      color: var(--ink);
      border-color: var(--green);
    }

    .modal-topline, .modal-heading, .modal-actions {
      display: flex;
      align-items: center;
    }

    .modal-topline {
      justify-content: space-between;
      gap: 12px;
      padding-right: 42px;
    }

    .modal-heading {
      align-items: flex-start;
      justify-content: space-between;
      gap: 18px;
      margin-top: 24px;
    }

    .modal-heading h2 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: clamp(32px, 5vw, 48px);
      font-weight: 500;
      letter-spacing: -0.04em;
      line-height: 1;
    }

    .modal-version {
      flex: 0 0 auto;
      padding-top: 7px;
      color: var(--muted);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
    }

    .modal-description {
      margin: 24px 0 0;
      color: var(--secondary);
      font-size: 15px;
      line-height: 1.65;
    }

    .modal-facts {
      display: grid;
      grid-template-columns: 1fr;
      gap: 12px;
      margin: 24px 0 0;
    }

    .modal-fact {
      padding: 13px 15px;
      border: 1px solid var(--line);
      border-radius: 12px;
      background: var(--filter-surface);
    }

    .modal-fact dt {
      margin-bottom: 5px;
      color: var(--subtle);
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }

    .modal-fact dd {
      margin: 0;
      color: var(--secondary);
      font-size: 13px;
      line-height: 1.45;
      overflow-wrap: anywhere;
    }

    .modal-capabilities {
      margin-top: 24px;
      padding-top: 20px;
      border-top: 1px solid var(--line);
    }

    .modal-capabilities h3 {
      margin: 0 0 8px;
      color: var(--subtle);
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }

    .modal-capabilities p {
      margin: 0;
      color: var(--secondary);
      font-size: 13px;
      line-height: 1.55;
      text-transform: lowercase;
    }

    .modal-actions {
      gap: 16px;
      flex-wrap: wrap;
      margin-top: 28px;
      padding-top: 20px;
      border-top: 1px solid var(--action-line);
    }

    .modal-actions :is(a, button) {
      font-size: 12px;
      font-weight: 750;
      text-decoration: none;
    }

    .modal-actions :is(a, button):hover { text-decoration: underline; text-underline-offset: 3px; }

    .modal-close-action {
      padding: 0;
      color: var(--muted);
      border: 0;
      background: transparent;
      cursor: pointer;
    }

    .empty-state {
      display: none;
      padding: 64px 24px;
      color: var(--muted);
      border: 1px dashed var(--line);
      border-radius: 18px;
      text-align: center;
    }

    .empty-state.is-visible { display: block; }

    .site-footer {
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 30px;
      padding: 32px 0 46px;
      color: var(--muted);
      border-top: 1px solid var(--soft-line);
      font-size: 12px;
    }

    .footer-links { display: flex; gap: 18px; flex-wrap: wrap; }
    .footer-links a { text-underline-offset: 3px; }

    .footer-links .reset-downloads {
      padding: 5px 9px;
      color: var(--green);
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--surface);
      font-weight: 750;
      text-decoration: none;
    }

    .footer-links .reset-downloads:hover {
      border-color: var(--green);
      text-decoration: none;
    }

    .footer-stack {
      display: flex;
      align-items: flex-end;
      flex-direction: column;
      gap: 18px;
    }

    .footer-preferences {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }

    .preference-control {
      display: grid;
      gap: 6px;
      color: var(--subtle);
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }

    .preference-menu {
      position: relative;
    }

    .preference-trigger {
      display: inline-flex;
      align-items: center;
      justify-content: space-between;
      gap: 18px;
      min-width: 126px;
      height: 36px;
      padding: 0 10px 0 11px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 9px;
      background: var(--surface);
      cursor: pointer;
      outline: none;
      text-align: left;
    }

    .preference-trigger:hover,
    .preference-trigger:focus-visible,
    .preference-trigger[aria-expanded="true"] {
      border-color: var(--green);
      box-shadow: 0 0 0 3px rgba(12, 96, 64, 0.12);
    }

    .preference-chevron {
      color: var(--subtle);
      font-size: 15px;
      line-height: 1;
      transition: transform 160ms ease;
    }

    .preference-trigger[aria-expanded="true"] .preference-chevron {
      transform: rotate(180deg);
    }

    .preference-options {
      position: absolute;
      right: 0;
      bottom: calc(100% + 8px);
      z-index: 20;
      display: grid;
      min-width: 100%;
      gap: 3px;
      padding: 5px;
      border: 1px solid var(--line);
      border-radius: 12px;
      background: var(--surface);
      box-shadow: var(--shadow);
      opacity: 0;
      pointer-events: none;
      transform: translateY(5px) scale(0.98);
      transform-origin: bottom right;
      transition: opacity 160ms ease, transform 160ms ease, visibility 160ms ease;
      visibility: hidden;
    }

    .preference-menu.is-open .preference-options {
      opacity: 1;
      pointer-events: auto;
      transform: translateY(0) scale(1);
      visibility: visible;
    }

    .preference-option {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 22px;
      min-height: 32px;
      padding: 0 9px;
      color: var(--secondary);
      border: 0;
      border-radius: 8px;
      background: transparent;
      cursor: pointer;
      font-size: 12px;
      text-align: left;
      white-space: nowrap;
    }

    .preference-option:hover,
    .preference-option:focus-visible,
    .preference-option[aria-selected="true"] {
      color: var(--green);
      background: color-mix(in srgb, var(--green) 10%, var(--surface));
      outline: none;
    }

    .preference-option[aria-selected="true"]::after {
      content: "✓";
      font-weight: 800;
    }

    @media (max-width: 900px) {
      .hero { grid-template-columns: 1fr; gap: 38px; padding-top: 68px; }
      .registry-note { max-width: 420px; }
      .package-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    }

    @media (max-width: 620px) {
      .shell { width: min(100% - 24px, 1180px); }
      .site-nav { min-height: 62px; }
      .nav-links a:first-child { display: none; }
      .hero { padding: 55px 0 54px; }
      h1 { font-size: clamp(48px, 17vw, 68px); }
      .catalog-heading { align-items: flex-start; flex-direction: column; gap: 8px; }
      .controls { grid-template-columns: 1fr; }
      .source-select { min-width: 0; }
      .package-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .package-card { min-height: 220px; }
      .site-footer { align-items: stretch; flex-direction: column; }
      .footer-stack { align-items: stretch; }
      .footer-preferences { justify-content: flex-start; }
      .package-modal-panel { padding: 26px 20px 22px; }
      .modal-facts { grid-template-columns: 1fr; }
    }

    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .package-card { transition: none; }
      .package-modal[open] { animation: none; }
    }
  </style>
</head>
<body>
  <header class="shell">
    <nav class="site-nav" aria-label="Primary navigation" data-i18n-aria="primaryNavigation">
      <a class="wordmark" href="./" aria-label="Marketplace home"><span class="mark" aria-hidden="true"></span>Marketplace</a>
      <div class="nav-links">
        <a href="#catalog" data-i18n="catalogNavigation">Catalog</a>
        <a class="nav-contribute" href="contributeschema/" data-i18n="contributeGuide">Contribute</a>
        <a href="https://github.com/chogng/marketplace">GitHub ↗</a>
      </div>
    </nav>
    <div class="hero">
      <div>
        <p class="eyebrow"><span class="live-dot" aria-hidden="true"></span><span data-i18n="eyebrow">Signed package registry</span></p>
        <h1><span data-i18n="heroLineOne">Useful parts,</span><br><span data-i18n="heroLineTwo">ready to plug in.</span></h1>
        <p class="hero-copy" data-i18n="heroCopy">Browse product integrations, reusable workflows, language tooling, MCP servers, and themes. Every package is validated, versioned, and published with signed metadata.</p>
      </div>
      <aside class="registry-note" aria-label="Registry summary" data-i18n-aria="registrySummary">
        <strong>{{PACKAGE_COUNT}}</strong>
        <span data-i18n="packageSummary">published packages across five capability families</span>
        <span class="secondary-stat"><b>{{OFFICIAL_COUNT}}</b> <span data-i18n="officialSummary">official packages, with provenance shown on every entry</span></span>
      </aside>
    </div>
  </header>

  <main class="shell catalog-section" id="catalog">
    <div class="catalog-heading">
      <h2 data-i18n="exploreCatalog">Explore the catalog</h2>
      <p class="result-count" id="visible-count" aria-live="polite">{{PACKAGE_COUNT}} packages shown</p>
    </div>
    <div class="controls" role="search">
      <label class="search-wrap">
        <input class="search-input" id="package-search" type="search" placeholder="Search names, descriptions, and capabilities…" autocomplete="off" aria-label="Search packages" data-i18n-placeholder="searchPlaceholder" data-i18n-aria="searchPackages">
      </label>
      <select class="source-select" id="source-filter" aria-label="Filter by package source" data-i18n-aria="filterSource">
        <option value="all" data-i18n="allSources">All sources</option>
        <option value="official" data-i18n="source-official">Official</option>
        <option value="thirdParty" data-i18n="source-thirdParty">Third party</option>
      </select>
    </div>
    <div class="filters" aria-label="Filter by package type" data-i18n-aria="filterType">
      {{PACKAGE_FILTERS}}
    </div>
    <section class="package-grid" aria-label="Marketplace packages" data-i18n-aria="marketplacePackages">
      {{PACKAGE_CARDS}}
    </section>
    <div class="empty-state" id="empty-state" data-i18n="emptyState">No packages match those filters. Try a broader search.</div>
  </main>

  <dialog class="package-modal" id="package-modal" aria-labelledby="package-modal-heading">
    <div class="package-modal-panel">
      <button class="modal-close" id="package-modal-close" type="button" aria-label="Close details" data-i18n-aria="closeModalAria">×</button>
      <div class="modal-topline">
        <span class="type-badge" id="package-modal-type"></span>
        <span class="source-badge" id="package-modal-source"></span>
      </div>
      <div class="modal-heading">
        <div>
          <h2 id="package-modal-heading"></h2>
        </div>
        <span class="modal-version" id="package-modal-version"></span>
      </div>
      <p class="modal-description" id="package-modal-description"></p>
      <dl class="modal-facts">
        <div class="modal-fact">
          <dt data-i18n="licenseLabel">License</dt>
          <dd id="package-modal-license"></dd>
        </div>
      </dl>
      <div class="modal-capabilities">
        <h3 data-i18n="capabilitiesLabel">Capabilities</h3>
        <p id="package-modal-capabilities"></p>
      </div>
      <div class="modal-actions">
        <a class="download" id="package-modal-download" href="#"><span data-i18n="downloadZip">Download .zip</span> <span aria-hidden="true">↓</span></a>
        <button class="modal-close-action" id="package-modal-close-action" type="button" data-i18n="closeModal">Close</button>
      </div>
    </div>
  </dialog>

  <footer class="shell site-footer">
    <span data-i18n="footerCopy">Published with independently verifiable TUF metadata. Published versions cannot be overwritten.</span>
    <div class="footer-stack">
      <div class="footer-preferences">
        <div class="preference-control">
          <span data-i18n="languageLabel">Language</span>
          <span class="preference-menu" data-language-menu>
            <button class="preference-trigger" id="language-switch" type="button" aria-haspopup="listbox" aria-expanded="false" aria-controls="language-options" aria-label="Language" data-i18n-aria="languageLabel">
              <span data-language-label>English</span>
              <span class="preference-chevron" aria-hidden="true">⌄</span>
            </button>
            <span class="preference-options" id="language-options" role="listbox" aria-label="Language options" data-i18n-aria="languageOptions">
              <button class="preference-option" type="button" role="option" data-language-option data-language-value="en" aria-selected="true">English</button>
              <button class="preference-option" type="button" role="option" data-language-option data-language-value="zh" aria-selected="false">中文</button>
            </span>
          </span>
        </div>
        <div class="preference-control">
          <span data-i18n="themeLabel">Theme</span>
          <span class="preference-menu" data-theme-menu>
            <button class="preference-trigger" id="theme-switch" type="button" aria-haspopup="listbox" aria-expanded="false" aria-controls="theme-options" aria-label="Theme" data-i18n-aria="themeLabel">
              <span data-theme-label>System</span>
              <span class="preference-chevron" aria-hidden="true">⌄</span>
            </button>
            <span class="preference-options" id="theme-options" role="listbox" aria-label="Theme options" data-i18n-aria="themeOptions">
              <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="system" aria-selected="true" data-i18n="themeSystem">System</button>
              <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="light" aria-selected="false" data-i18n="themeLight">Light</button>
              <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="dark" aria-selected="false" data-i18n="themeDark">Dark</button>
            </span>
          </span>
        </div>
      </div>
      <div class="footer-links">
        <a href="metadata/timestamp.json">Timestamp</a>
        <a href="metadata/snapshot.json">Snapshot</a>
        <a href="metadata/targets.json">Targets</a>
        <a href="targets/marketplace/languages/index.json" data-i18n="languageIndex">Language index</a>
        <a class="reset-downloads" href="https://github.com/chogng/marketplace/actions/workflows/publish.yml" target="_blank" rel="noopener noreferrer" data-i18n="resetDownloads">Reset a download count ↗</a>
      </div>
    </div>
  </footer>

  <script>
    (() => {
      const cards = [...document.querySelectorAll('[data-package]')];
      const search = document.querySelector('#package-search');
      const source = document.querySelector('#source-filter');
      const filters = [...document.querySelectorAll('[data-filter]')];
      const count = document.querySelector('#visible-count');
      const empty = document.querySelector('#empty-state');
      const languageSwitch = document.querySelector('#language-switch');
      const languageMenu = document.querySelector('[data-language-menu]');
      const languageOptions = [...languageMenu.querySelectorAll('[data-language-option]')];
      const languageValue = languageSwitch.querySelector('[data-language-label]');
      const themeSwitch = document.querySelector('#theme-switch');
      const themeMenu = document.querySelector('[data-theme-menu]');
      const themeOptions = [...themeMenu.querySelectorAll('[data-theme-option]')];
      const themeValue = themeSwitch.querySelector('[data-theme-label]');
      const resetButtons = [...document.querySelectorAll('[data-reset-download]')];
      const cardOpenTargets = [...document.querySelectorAll('[data-open-package]')];
      const sourceLinks = [...document.querySelectorAll('.source-link')];
      const packageModal = document.querySelector('#package-modal');
      const packageModalClose = document.querySelector('#package-modal-close');
      const packageModalCloseAction = document.querySelector('#package-modal-close-action');
      const packageModalType = document.querySelector('#package-modal-type');
      const packageModalSource = document.querySelector('#package-modal-source');
      const packageModalHeading = document.querySelector('#package-modal-heading');
      const packageModalVersion = document.querySelector('#package-modal-version');
      const packageModalDescription = document.querySelector('#package-modal-description');
      const packageModalLicense = document.querySelector('#package-modal-license');
      const packageModalCapabilities = document.querySelector('#package-modal-capabilities');
      const packageModalDownload = document.querySelector('#package-modal-download');
      const resetWorkflow = 'https://github.com/chogng/marketplace/actions/workflows/publish.yml';
      const translations = {
        en: {
          title: 'Marketplace — signed packages for compatible hosts',
          primaryNavigation: 'Primary navigation',
          catalogNavigation: 'Catalog',
          contributeGuide: 'Contribute',
          eyebrow: 'Signed package registry',
          heroLineOne: 'Useful parts,',
          heroLineTwo: 'ready to plug in.',
          heroCopy: 'Browse product integrations, reusable workflows, language tooling, MCP servers, and themes. Every package is validated, versioned, and published with signed metadata.',
          registrySummary: 'Registry summary',
          packageSummary: 'published packages across five capability families',
          officialSummary: 'official packages, with provenance shown on every entry',
          exploreCatalog: 'Explore the catalog',
          searchPlaceholder: 'Search names, descriptions, and capabilities…',
          searchPackages: 'Search packages',
          filterSource: 'Filter by package source',
          allSources: 'All sources',
          'source-official': 'Official',
          'source-thirdParty': 'Third party',
          filterType: 'Filter by package type',
          marketplacePackages: 'Marketplace packages',
          emptyState: 'No packages match those filters. Try a broader search.',
          footerCopy: 'Published with independently verifiable TUF metadata. Published versions cannot be overwritten.',
          languageLabel: 'Language',
          languageOptions: 'Language options',
          themeLabel: 'Theme',
          themeOptions: 'Theme options',
          themeSystem: 'System',
          themeLight: 'Light',
          themeDark: 'Dark',
          languageIndex: 'Language index',
          resetDownloads: 'Reset a download count ↗',
          filterAll: 'All',
          'filter-plugin': 'Plugins',
          'filter-skill': 'Skills',
          'filter-mcp': 'MCP servers',
          'filter-language': 'Languages',
          'filter-theme': 'Themes',
          'type-plugin': 'Plugin',
          'type-skill': 'Skill',
          'type-mcp': 'MCP',
          'type-language': 'Language',
          'type-theme': 'Theme',
          downloadZip: 'Download .zip',
          resetCount: 'Reset count ↗',
          openPackage: 'View package details',
          packageDetails: 'Package details',
          licenseLabel: 'License',
          capabilitiesLabel: 'Capabilities',
          closeModal: 'Close',
          closeModalAria: 'Close details'
        },
        zh: {
          title: 'Marketplace — 经过签名验证的软件包目录',
          primaryNavigation: '主导航',
          catalogNavigation: '目录',
          contributeGuide: '投稿指南',
          eyebrow: '已签名的软件包目录',
          heroLineOne: '实用能力，',
          heroLineTwo: '即插即用。',
          heroCopy: '浏览产品集成、可复用工作流、语言工具、MCP 服务和主题。每个软件包都经过校验、版本化，并通过签名元数据发布。',
          registrySummary: '目录概览',
          packageSummary: '个已发布软件包，覆盖五类能力',
          officialSummary: '个官方软件包，每个条目均展示来源',
          exploreCatalog: '浏览目录',
          searchPlaceholder: '搜索名称、描述和能力…',
          searchPackages: '搜索软件包',
          filterSource: '按软件包来源筛选',
          allSources: '全部来源',
          'source-official': '官方',
          'source-thirdParty': '第三方',
          filterType: '按软件包类型筛选',
          marketplacePackages: 'Marketplace 软件包',
          emptyState: '没有符合当前条件的软件包，请尝试更宽泛的搜索。',
          footerCopy: '使用可独立验证的 TUF 元数据发布；已发布版本不可被其他内容覆盖。',
          languageLabel: '语言',
          languageOptions: '语言选项',
          themeLabel: '主题',
          themeOptions: '主题选项',
          themeSystem: '跟随系统',
          themeLight: '浅色',
          themeDark: '深色',
          languageIndex: '语言索引',
          resetDownloads: '重置下载量 ↗',
          filterAll: '全部',
          'filter-plugin': '插件',
          'filter-skill': '技能',
          'filter-mcp': 'MCP 服务',
          'filter-language': '语言',
          'filter-theme': '主题',
          'type-plugin': '插件',
          'type-skill': '技能',
          'type-mcp': 'MCP',
          'type-language': '语言',
          'type-theme': '主题',
          downloadZip: '下载 .zip',
          resetCount: '重置计数 ↗',
          openPackage: '查看软件包详情',
          packageDetails: '软件包详情',
          licenseLabel: '许可证',
          capabilitiesLabel: '能力',
          closeModal: '关闭',
          closeModalAria: '关闭详情'
        }
      };
      let language = document.documentElement.lang === 'zh' ? 'zh' : 'en';
      let selectedType = 'all';
      let activeCard = null;
      let lastOpenTarget = null;

      const formatNumber = (value) => new Intl.NumberFormat(language === 'zh' ? 'zh-CN' : 'en').format(value);

      const localizeCardCounts = () => {
        cards.forEach((card) => {
          const capability = card.querySelector('[data-capability-count]');
          const capabilityCount = Number(capability.dataset.capabilityCount);
          capability.textContent = language === 'zh'
            ? `${formatNumber(capabilityCount)} 项能力`
            : `${formatNumber(capabilityCount)} ${capabilityCount === 1 ? 'capability' : 'capabilities'}`;

          const languageCountElement = card.querySelector('[data-language-count]');
          if (languageCountElement) {
            const languageCount = Number(languageCountElement.dataset.languageCount);
            languageCountElement.textContent = language === 'zh'
              ? `${formatNumber(languageCount)} 种语言`
              : `${formatNumber(languageCount)} ${languageCount === 1 ? 'language' : 'languages'}`;
          }

          const downloads = card.querySelector('[data-download-count]');
          if (downloads.dataset.count) {
            const downloadCount = Number(downloads.dataset.count);
            downloads.textContent = language === 'zh'
              ? `${formatNumber(downloadCount)} 次下载`
              : `${formatNumber(downloadCount)} ${downloadCount === 1 ? 'download' : 'downloads'}`;
          } else {
            downloads.textContent = language === 'zh' ? '下载量 —' : '— downloads';
          }
        });
      };

      const renderPackageModal = (card) => {
        const type = card.querySelector('.type-badge');
        const sourceBadge = card.querySelector('.source-badge');
        const heading = card.querySelector('.card-heading h2');
        const version = card.dataset.packageVersion || '';
        const description = card.dataset.packageDescription || '';
        const license = card.querySelector('.package-license');
        const capabilities = card.dataset.packageCapabilities;
        const download = card.querySelector('[data-download-link]');

        packageModalType.className = type.className;
        packageModalType.textContent = type.textContent;
        packageModalSource.textContent = sourceBadge.textContent;
        packageModalHeading.textContent = heading.textContent;
        packageModalVersion.textContent = version ? `v${version}` : '';
        packageModalDescription.textContent = description;
        packageModalLicense.textContent = license ? license.textContent : '—';
        packageModalCapabilities.textContent = capabilities || '—';
        packageModalDownload.href = download.href;
      };

      const closePackageModal = () => {
        if (packageModal.open) packageModal.close();
      };

      const syncThemeMenu = (theme) => {
        const selectedOption = themeOptions.find((option) => option.dataset.themeValue === theme) || themeOptions[0];
        const selectedTheme = selectedOption.dataset.themeValue;
        themeSwitch.dataset.value = selectedTheme;
        themeValue.textContent = selectedOption.textContent.trim();
        themeOptions.forEach((option) => {
          option.setAttribute('aria-selected', String(option === selectedOption));
        });
      };

      const closeThemeMenu = (restoreFocus = false) => {
        themeMenu.classList.remove('is-open');
        themeSwitch.setAttribute('aria-expanded', 'false');
        if (restoreFocus) themeSwitch.focus();
      };

      const openThemeMenu = () => {
        themeMenu.classList.add('is-open');
        themeSwitch.setAttribute('aria-expanded', 'true');
      };

      const setTheme = (nextTheme, persist = true) => {
        const theme = ['system', 'light', 'dark'].includes(nextTheme) ? nextTheme : 'system';
        if (theme === 'system') delete document.documentElement.dataset.theme;
        else document.documentElement.dataset.theme = theme;
        syncThemeMenu(theme);
        if (persist) {
          try { localStorage.setItem('marketplace-theme', theme); } catch (_) {}
        }
      };

      const focusThemeOption = (index) => {
        themeOptions[(index + themeOptions.length) % themeOptions.length].focus();
      };

      themeSwitch.addEventListener('click', () => {
        if (themeMenu.classList.contains('is-open')) closeThemeMenu();
        else openThemeMenu();
      });
      themeSwitch.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          closeThemeMenu(true);
        } else if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          openThemeMenu();
          focusThemeOption(0);
        } else if (event.key === 'ArrowUp') {
          event.preventDefault();
          openThemeMenu();
          focusThemeOption(-1);
        }
      });
      themeOptions.forEach((option, index) => {
        option.addEventListener('click', () => {
          setTheme(option.dataset.themeValue);
          closeThemeMenu(true);
        });
        option.addEventListener('keydown', (event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault();
            focusThemeOption(index + 1);
          } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            focusThemeOption(index - 1);
          } else if (event.key === 'Escape') {
            event.preventDefault();
            closeThemeMenu(true);
          } else if (event.key === 'Tab') {
            closeThemeMenu();
          }
        });
      });
      document.addEventListener('click', (event) => {
        if (!themeMenu.contains(event.target)) closeThemeMenu();
      });

      const syncLanguageMenu = (nextLanguage) => {
        const selectedOption = languageOptions.find((option) => option.dataset.languageValue === nextLanguage) || languageOptions[0];
        const selectedLanguage = selectedOption.dataset.languageValue;
        languageSwitch.dataset.value = selectedLanguage;
        languageValue.textContent = selectedOption.textContent.trim();
        languageOptions.forEach((option) => {
          option.setAttribute('aria-selected', String(option === selectedOption));
        });
      };

      const closeLanguageMenu = (restoreFocus = false) => {
        languageMenu.classList.remove('is-open');
        languageSwitch.setAttribute('aria-expanded', 'false');
        if (restoreFocus) languageSwitch.focus();
      };

      const openLanguageMenu = () => {
        languageMenu.classList.add('is-open');
        languageSwitch.setAttribute('aria-expanded', 'true');
      };

      const focusLanguageOption = (index) => {
        languageOptions[(index + languageOptions.length) % languageOptions.length].focus();
      };

      languageSwitch.addEventListener('click', () => {
        if (languageMenu.classList.contains('is-open')) closeLanguageMenu();
        else openLanguageMenu();
      });
      languageSwitch.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          closeLanguageMenu(true);
        } else if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          openLanguageMenu();
          focusLanguageOption(0);
        } else if (event.key === 'ArrowUp') {
          event.preventDefault();
          openLanguageMenu();
          focusLanguageOption(-1);
        }
      });
      languageOptions.forEach((option, index) => {
        option.addEventListener('click', () => {
          applyLanguage(option.dataset.languageValue);
          closeLanguageMenu(true);
        });
        option.addEventListener('keydown', (event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault();
            focusLanguageOption(index + 1);
          } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            focusLanguageOption(index - 1);
          } else if (event.key === 'Escape') {
            event.preventDefault();
            closeLanguageMenu(true);
          } else if (event.key === 'Tab') {
            closeLanguageMenu();
          }
        });
      });
      document.addEventListener('click', (event) => {
        if (!languageMenu.contains(event.target)) closeLanguageMenu();
      });

      const applyLanguage = (nextLanguage) => {
        language = nextLanguage === 'zh' ? 'zh' : 'en';
        const copy = translations[language];
        document.documentElement.lang = language;
        document.title = copy.title;
        document.querySelectorAll('[data-i18n]').forEach((element) => {
          const translated = copy[element.dataset.i18n];
          if (translated) element.textContent = translated;
        });
        document.querySelectorAll('[data-i18n-placeholder]').forEach((element) => {
          const translated = copy[element.dataset.i18nPlaceholder];
          if (translated) element.placeholder = translated;
        });
        document.querySelectorAll('[data-i18n-aria]').forEach((element) => {
          const translated = copy[element.dataset.i18nAria];
          if (translated) element.setAttribute('aria-label', translated);
        });
        syncLanguageMenu(language);
        syncThemeMenu(themeSwitch.dataset.value || 'system');
        resetButtons.forEach((button) => {
          const reference = button.dataset.resetRef;
          button.setAttribute('aria-label', language === 'zh'
            ? `重置 ${reference} 的下载量`
            : `Reset the download count for ${reference}`);
        });
        try { localStorage.setItem('marketplace-language', language); } catch (_) {}
        localizeCardCounts();
        if (activeCard) renderPackageModal(activeCard);
        update();
      };

      const update = () => {
        const query = search.value.trim().toLowerCase();
        let visible = 0;
        cards.forEach((card) => {
          const matchesType = selectedType === 'all' || card.dataset.type === selectedType;
          const matchesSource = source.value === 'all' || card.dataset.source === source.value;
          const matchesQuery = !query || card.dataset.search.includes(query);
          const show = matchesType && matchesSource && matchesQuery;
          card.hidden = !show;
          if (show) visible += 1;
        });
        count.textContent = language === 'zh'
          ? `显示 ${formatNumber(visible)} 个软件包`
          : `${formatNumber(visible)} ${visible === 1 ? 'package' : 'packages'} shown`;
        empty.classList.toggle('is-visible', visible === 0);
      };

      const hydrateDownloads = async () => {
        try {
          const response = await fetch('https://api.github.com/repos/chogng/marketplace/releases?per_page=100', {
            headers: { Accept: 'application/vnd.github+json' }
          });
          if (!response.ok) return;
          const releases = await response.json();
          const byTag = new Map(releases.map((release) => [release.tag_name, release]));
          cards.forEach((card) => {
            const release = byTag.get(card.dataset.releaseTag);
            const asset = release?.assets?.find((candidate) => candidate.name === card.dataset.releaseAsset);
            if (!asset) return;
            const downloads = card.querySelector('[data-download-count]');
            downloads.dataset.count = String(asset.download_count);
            downloads.dataset.state = 'ready';
            card.querySelector('[data-download-link]').href = asset.browser_download_url;
          });
          localizeCardCounts();
        } catch (_) {}
      };

      filters.forEach((button) => {
        button.addEventListener('click', () => {
          selectedType = button.dataset.filter;
          filters.forEach((candidate) => {
            const active = candidate === button;
            candidate.classList.toggle('is-active', active);
            candidate.setAttribute('aria-pressed', String(active));
          });
          update();
        });
      });
      search.addEventListener('input', update);
      source.addEventListener('change', update);
      const openPackageModal = (target) => {
        const card = target.closest('[data-package]');
        if (!card) return;
        activeCard = card;
        lastOpenTarget = target;
        target.setAttribute('aria-expanded', 'true');
        renderPackageModal(card);
        packageModal.showModal();
      };

      cardOpenTargets.forEach((target) => {
        target.addEventListener('click', () => openPackageModal(target));
        target.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openPackageModal(target);
          }
        });
      });
      sourceLinks.forEach((link) => {
        link.addEventListener('click', (event) => event.stopPropagation());
        link.addEventListener('keydown', (event) => event.stopPropagation());
      });
      packageModalClose.addEventListener('click', closePackageModal);
      packageModalCloseAction.addEventListener('click', closePackageModal);
      packageModal.addEventListener('click', (event) => {
        if (event.target === packageModal) closePackageModal();
      });
      packageModal.addEventListener('close', () => {
        activeCard = null;
        lastOpenTarget?.setAttribute('aria-expanded', 'false');
        lastOpenTarget?.focus();
        lastOpenTarget = null;
      });
      resetButtons.forEach((button) => {
        button.addEventListener('click', () => {
          if (navigator.clipboard?.writeText) {
            navigator.clipboard.writeText(button.dataset.resetRef).catch(() => {});
          }
          window.open(resetWorkflow, '_blank', 'noopener,noreferrer');
        });
      });
      let storedTheme = 'system';
      try { storedTheme = localStorage.getItem('marketplace-theme') || 'system'; } catch (_) {}
      setTheme(storedTheme, false);
      applyLanguage(language);
      hydrateDownloads();
    })();
  </script>
</body>
</html>
"##;

const CONTRIBUTION_PAGE_TEMPLATE: &str = r###"<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Marketplace Schema 2 package contribution guide.">
  <meta name="color-scheme" content="light dark">
  <title>Schema 2 投稿指南 — Marketplace</title>
  <script>
    (() => {
      try {
        const theme = localStorage.getItem('marketplace-theme');
        if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
      } catch (_) {}
    })();
  </script>
  <style>
    :root {
      --paper: #f2f0e8;
      --surface: #fbfaf5;
      --ink: #13271f;
      --muted: #68736d;
      --secondary: #52615a;
      --subtle: #829088;
      --faint: #8b948f;
      --line: #d6d8ce;
      --soft-line: rgba(19, 39, 31, 0.16);
      --body-top: #f7f5ee;
      --body-accent: rgba(217, 111, 50, 0.14);
      --green: #0c6040;
      --green-dark: #08452f;
      --orange: #d96f32;
      --blue: #3c6f91;
      --code: #18231d;
      --code-ink: #eaf2ec;
      --code-muted: #9eb4a4;
      --shadow: 0 14px 36px rgba(27, 48, 38, 0.08);
    }

    :root[data-theme="dark"] {
      --paper: #101713;
      --surface: #17211b;
      --ink: #edf4ef;
      --muted: #a6b1aa;
      --secondary: #bdc8c1;
      --subtle: #94a199;
      --faint: #8d9a92;
      --line: #35423a;
      --soft-line: rgba(226, 239, 231, 0.16);
      --body-top: #0d120f;
      --body-accent: rgba(217, 111, 50, 0.1);
      --green: #6bd3a1;
      --green-dark: #176a48;
      --orange: #f19158;
      --blue: #78afd1;
      --code: #0b100d;
      --code-ink: #edf7ef;
      --code-muted: #93ad9b;
      --shadow: 0 16px 40px rgba(0, 0, 0, 0.28);
      color-scheme: dark;
    }

    @media (prefers-color-scheme: dark) {
      :root:not([data-theme]) {
        --paper: #101713;
        --surface: #17211b;
        --ink: #edf4ef;
        --muted: #a6b1aa;
        --secondary: #bdc8c1;
        --subtle: #94a199;
        --faint: #8d9a92;
        --line: #35423a;
        --soft-line: rgba(226, 239, 231, 0.16);
        --body-top: #0d120f;
        --body-accent: rgba(217, 111, 50, 0.1);
        --green: #6bd3a1;
        --green-dark: #176a48;
        --orange: #f19158;
        --blue: #78afd1;
        --code: #0b100d;
        --code-ink: #edf7ef;
        --code-muted: #93ad9b;
        --shadow: 0 16px 40px rgba(0, 0, 0, 0.28);
        color-scheme: dark;
      }
    }

    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      color: var(--ink);
      background:
        radial-gradient(circle at 88% 3%, var(--body-accent), transparent 24rem),
        linear-gradient(180deg, var(--body-top) 0, var(--paper) 34rem);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    a { color: inherit; }
    button, select { font: inherit; }
    .shell { width: min(1060px, calc(100% - 40px)); margin-inline: auto; }
    .site-nav {
      display: flex;
      align-items: center;
      justify-content: space-between;
      min-height: 72px;
      border-bottom: 1px solid var(--soft-line);
    }
    .wordmark {
      display: inline-flex;
      align-items: center;
      gap: 11px;
      font-size: 15px;
      font-weight: 760;
      letter-spacing: -0.01em;
      text-decoration: none;
    }
    .mark {
      position: relative;
      width: 25px;
      height: 25px;
      border: 2px solid var(--ink);
      border-radius: 7px;
      transform: rotate(8deg);
    }
    .mark::after {
      content: "";
      position: absolute;
      inset: 5px;
      border-radius: 3px;
      background: var(--orange);
    }
    .nav-links { display: flex; align-items: center; gap: 22px; }
    .nav-links a {
      color: var(--muted);
      font-size: 14px;
      font-weight: 650;
      text-decoration: none;
    }
    .nav-links a:hover { color: var(--ink); }
    .nav-links .is-current {
      padding: 8px 12px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--surface);
    }
    .hero {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 48px;
      align-items: end;
      padding: 84px 0 72px;
    }
    .eyebrow {
      display: flex;
      align-items: center;
      gap: 9px;
      margin: 0 0 20px;
      color: var(--green);
      font-size: 12px;
      font-weight: 800;
      letter-spacing: 0.14em;
      text-transform: uppercase;
    }
    .live-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #1d9b63;
      box-shadow: 0 0 0 5px rgba(29, 155, 99, 0.12);
    }
    h1, h2, h3, p { margin-top: 0; }
    h1 {
      max-width: 760px;
      margin-bottom: 20px;
      font-size: clamp(48px, 8vw, 88px);
      line-height: 0.96;
      letter-spacing: -0.065em;
    }
    .hero-copy {
      max-width: 650px;
      margin-bottom: 0;
      color: var(--secondary);
      font-size: 19px;
      line-height: 1.65;
    }
    .hero-actions {
      display: grid;
      gap: 12px;
      min-width: 190px;
    }
    .primary-action, .secondary-action {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 46px;
      padding: 0 16px;
      border-radius: 11px;
      font-size: 13px;
      font-weight: 780;
      text-decoration: none;
    }
    .primary-action { color: #fff; background: var(--green); box-shadow: var(--shadow); }
    .primary-action:hover { background: var(--green-dark); }
    .secondary-action { color: var(--ink); border: 1px solid var(--line); background: var(--surface); }
    .secondary-action:hover { border-color: var(--green); }
    .guide-nav {
      position: sticky;
      top: 12px;
      z-index: 2;
      display: flex;
      gap: 7px;
      overflow-x: auto;
      margin-bottom: 58px;
      padding: 7px;
      border: 1px solid var(--line);
      border-radius: 14px;
      background: color-mix(in srgb, var(--surface) 92%, transparent);
      box-shadow: var(--shadow);
      scrollbar-width: none;
    }
    .guide-nav::-webkit-scrollbar { display: none; }
    .guide-nav a {
      flex: 0 0 auto;
      padding: 10px 13px;
      color: var(--muted);
      border-radius: 9px;
      font-size: 12px;
      font-weight: 760;
      text-decoration: none;
      white-space: nowrap;
    }
    .guide-nav a:hover, .guide-nav a:focus-visible { color: var(--ink); background: var(--paper); }
    .guide-section {
      padding: 58px 0 64px;
      border-top: 1px solid var(--soft-line);
      scroll-margin-top: 90px;
    }
    .section-heading { max-width: 720px; margin-bottom: 28px; }
    .section-number {
      margin-bottom: 12px;
      color: var(--orange);
      font-size: 11px;
      font-weight: 850;
      letter-spacing: 0.15em;
      text-transform: uppercase;
    }
    h2 {
      margin-bottom: 12px;
      font-size: clamp(30px, 4vw, 48px);
      line-height: 1.04;
      letter-spacing: -0.045em;
    }
    .section-heading p, .guide-section > p {
      color: var(--secondary);
      font-size: 16px;
      line-height: 1.7;
    }
    .template-grid, .principle-grid {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 12px;
      margin: 30px 0;
    }
    .principle-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .template-card, .principle-card, .info-card {
      padding: 20px;
      border: 1px solid var(--line);
      border-radius: 15px;
      background: var(--surface);
    }
    .template-card { min-height: 178px; }
    .template-card h3, .principle-card h3, .info-card h3 { margin-bottom: 8px; font-size: 17px; }
    .template-card p, .principle-card p, .info-card p {
      margin-bottom: 18px;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.6;
    }
    .template-card a, .inline-link {
      color: var(--green);
      font-size: 12px;
      font-weight: 780;
      text-underline-offset: 3px;
    }
    .code-panel {
      overflow: hidden;
      margin-top: 28px;
      border: 1px solid rgba(19, 39, 31, 0.18);
      border-radius: 15px;
      background: var(--code);
      box-shadow: var(--shadow);
    }
    .code-label {
      padding: 11px 16px;
      color: var(--code-muted);
      border-bottom: 1px solid rgba(234, 242, 236, 0.12);
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.14em;
      text-transform: uppercase;
    }
    pre {
      overflow-x: auto;
      margin: 0;
      padding: 21px 22px 23px;
      color: var(--code-ink);
      font: 13px/1.75 "SFMono-Regular", Consolas, "Liberation Mono", monospace;
      tab-size: 2;
    }
    .split {
      display: grid;
      grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
      gap: 18px;
      align-items: start;
    }
    .callout {
      margin-top: 22px;
      padding: 17px 18px;
      color: var(--secondary);
      border-left: 3px solid var(--orange);
      background: color-mix(in srgb, var(--surface) 78%, var(--orange) 6%);
      font-size: 14px;
      line-height: 1.65;
    }
    .callout strong { color: var(--ink); }
    .principle-card { min-height: 188px; }
    .principle-index {
      display: block;
      margin-bottom: 26px;
      color: var(--orange);
      font: 800 11px/1 "SFMono-Regular", Consolas, monospace;
    }
    .verify-grid {
      display: grid;
      grid-template-columns: minmax(0, 0.82fr) minmax(0, 1.18fr);
      gap: 20px;
      align-items: start;
    }
    .check-list { display: grid; gap: 10px; padding: 0; margin: 0; list-style: none; }
    .check-list li {
      display: grid;
      grid-template-columns: 22px 1fr;
      gap: 10px;
      padding: 13px 0;
      color: var(--secondary);
      border-bottom: 1px solid var(--soft-line);
      font-size: 14px;
      line-height: 1.55;
    }
    .check-list li::before { content: "✓"; color: var(--green); font-weight: 900; }
    .pr-card {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 30px;
      align-items: center;
      padding: 28px;
      border: 1px solid var(--line);
      border-radius: 18px;
      background: var(--surface);
      box-shadow: var(--shadow);
    }
    .pr-card h3 { margin-bottom: 10px; font-size: 23px; letter-spacing: -0.025em; }
    .pr-card p { max-width: 620px; margin-bottom: 0; color: var(--secondary); font-size: 14px; line-height: 1.65; }
    .pr-links { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 24px; }
    .site-footer {
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 24px;
      padding: 32px 0 48px;
      color: var(--muted);
      border-top: 1px solid var(--soft-line);
      font-size: 12px;
      line-height: 1.6;
    }
    .footer-stack { display: flex; align-items: flex-end; flex-direction: column; gap: 15px; }
    .footer-links { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 16px; }
    .footer-links a { text-underline-offset: 3px; }
    .preference-control { display: flex; align-items: center; gap: 8px; }
    .preference-menu { position: relative; }
    .preference-trigger {
      display: inline-flex;
      align-items: center;
      justify-content: space-between;
      gap: 18px;
      min-width: 126px;
      height: 32px;
      padding: 0 9px 0 10px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--surface);
      cursor: pointer;
      outline: none;
      text-align: left;
    }
    .preference-trigger:hover,
    .preference-trigger:focus-visible,
    .preference-trigger[aria-expanded="true"] {
      border-color: var(--green);
      box-shadow: 0 0 0 3px rgba(12, 96, 64, 0.12);
    }
    .preference-chevron {
      color: var(--subtle);
      font-size: 15px;
      line-height: 1;
      transition: transform 160ms ease;
    }
    .preference-trigger[aria-expanded="true"] .preference-chevron { transform: rotate(180deg); }
    .preference-options {
      position: absolute;
      right: 0;
      bottom: calc(100% + 8px);
      z-index: 20;
      display: grid;
      min-width: 100%;
      gap: 3px;
      padding: 5px;
      border: 1px solid var(--line);
      border-radius: 12px;
      background: var(--surface);
      box-shadow: var(--shadow);
      opacity: 0;
      pointer-events: none;
      transform: translateY(5px) scale(0.98);
      transform-origin: bottom right;
      transition: opacity 160ms ease, transform 160ms ease, visibility 160ms ease;
      visibility: hidden;
    }
    .preference-menu.is-open .preference-options {
      opacity: 1;
      pointer-events: auto;
      transform: translateY(0) scale(1);
      visibility: visible;
    }
    .preference-option {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 22px;
      min-height: 30px;
      padding: 0 9px;
      color: var(--secondary);
      border: 0;
      border-radius: 8px;
      background: transparent;
      cursor: pointer;
      font-size: 12px;
      text-align: left;
      white-space: nowrap;
    }
    .preference-option:hover,
    .preference-option:focus-visible,
    .preference-option[aria-selected="true"] {
      color: var(--green);
      background: color-mix(in srgb, var(--green) 10%, var(--surface));
      outline: none;
    }
    .preference-option[aria-selected="true"]::after {
      content: "✓";
      font-weight: 800;
    }
    @media (max-width: 900px) {
      .template-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .hero { grid-template-columns: 1fr; gap: 30px; }
      .hero-actions { display: flex; flex-wrap: wrap; min-width: 0; }
    }
    @media (max-width: 680px) {
      .shell { width: min(100% - 24px, 1060px); }
      .site-nav { min-height: 62px; }
      .nav-links { gap: 12px; }
      .nav-links a:first-child { display: none; }
      .hero { padding: 56px 0 54px; }
      h1 { font-size: clamp(48px, 16vw, 74px); }
      .hero-copy { font-size: 17px; }
      .guide-nav { top: 8px; margin-bottom: 38px; }
      .guide-section { padding: 45px 0 50px; }
      .template-grid, .principle-grid, .split, .verify-grid { grid-template-columns: 1fr; }
      .template-card { min-height: 0; }
      .pr-card { grid-template-columns: 1fr; padding: 22px; }
      .site-footer { align-items: stretch; flex-direction: column; }
      .footer-stack { align-items: flex-start; }
      .footer-links { justify-content: flex-start; }
    }
    @media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
  </style>
</head>
<body>
  <header class="shell">
    <nav class="site-nav" aria-label="主导航">
      <a class="wordmark" href="../" aria-label="Marketplace 首页"><span class="mark" aria-hidden="true"></span>Marketplace</a>
      <div class="nav-links">
        <a href="../#catalog">目录</a>
        <a class="is-current" href="./" aria-current="page">投稿指南</a>
        <a href="https://github.com/chogng/marketplace">GitHub ↗</a>
      </div>
    </nav>
    <div class="hero">
      <div>
        <p class="eyebrow"><span class="live-dot" aria-hidden="true"></span>P1 · CONTRIBUTION GUIDE</p>
        <h1>把能力提交进 Marketplace。</h1>
        <p class="hero-copy">从 Schema 2 模板开始，完成目录、权限和验证，再用一个可复核的 PR 进入审查。下面的导航会带你直接跳到每个投稿环节。</p>
      </div>
      <div class="hero-actions">
        <a class="primary-action" href="https://github.com/chogng/marketplace/compare" target="_blank" rel="noopener noreferrer">打开 PR 入口 ↗</a>
        <a class="secondary-action" href="../#catalog">返回软件包目录</a>
      </div>
    </div>
  </header>

  <main class="shell">
    <nav class="guide-nav" aria-label="投稿指南导航">
      <a href="#schema">Schema 2</a>
      <a href="#layout">模板与目录</a>
      <a href="#permissions">权限审查</a>
      <a href="#verify">验证命令</a>
      <a href="#pr">提交 PR</a>
    </nav>

    <section class="guide-section" id="schema">
      <div class="section-heading">
        <p class="section-number">01 / SCHEMA 2</p>
        <h2>先从匹配的模板开始。</h2>
        <p>新 package 使用 <strong>schemaVersion: 2</strong>。选择一个 family 模板，保留中性的起始结构，再替换 identity、说明和 capability。不要为新 package 添加 consumer-specific metadata。</p>
      </div>
      <div class="template-grid">
        <article class="template-card"><h3>Plugin</h3><p>完整产品集成，至少包含 Connector 或 MCP。</p><a href="https://github.com/chogng/marketplace/tree/main/templates/plugin" target="_blank" rel="noopener noreferrer">打开模板 ↗</a></article>
        <article class="template-card"><h3>Skill</h3><p>一个可独立安装的工作流，入口是 skill/SKILL.md。</p><a href="https://github.com/chogng/marketplace/tree/main/templates/skill" target="_blank" rel="noopener noreferrer">打开模板 ↗</a></article>
        <article class="template-card"><h3>MCP</h3><p>一个 MCP capability，可用 stdio 或 HTTP transport。</p><a href="https://github.com/chogng/marketplace/tree/main/templates/mcp" target="_blank" rel="noopener noreferrer">打开模板 ↗</a></article>
        <article class="template-card"><h3>Language</h3><p>语言资产与可选的、明确 runtime 的 LSP server。</p><a href="https://github.com/chogng/marketplace/tree/main/templates/language" target="_blank" rel="noopener noreferrer">打开模板 ↗</a></article>
        <article class="template-card"><h3>Theme</h3><p>可移植的静态主题，暴露 theme/ asset。</p><a href="https://github.com/chogng/marketplace/tree/main/templates/theme" target="_blank" rel="noopener noreferrer">打开模板 ↗</a></article>
      </div>
      <div class="code-panel">
        <div class="code-label">最小 Schema 2 catalog 示例</div>
        <pre><code>{
  "schemaVersion": 2,
  "packageType": "skill",
  "source": "thirdParty",
  "id": "example/example-workflow",
  "version": "0.1.0",
  "displayName": "Example Workflow",
  "description": "A reusable workflow.",
  "license": "MIT",
  "capabilities": [
    { "kind": "skill", "id": "example-workflow", "path": "skill" }
  ]
}</code></pre>
      </div>
    </section>

    <section class="guide-section" id="layout">
      <div class="section-heading">
        <p class="section-number">02 / TEMPLATE &amp; LAYOUT</p>
        <h2>Payload 和 catalog 成对出现。</h2>
        <p>版本目录是不可变的。每个 payload 都必须有一个匹配的 catalog 记录；publisher ID 用于身份和签名，但不参与物理目录层级。</p>
      </div>
      <div class="split">
        <div class="info-card">
          <h3>对应关系</h3>
          <p>把模板中的 <code>package/</code> 和 <code>catalog.json</code> 分别放到对应 family 的 source root 与 catalog root。</p>
          <p><a class="inline-link" href="https://github.com/chogng/marketplace/blob/main/docs/package-authoring.md" target="_blank" rel="noopener noreferrer">阅读完整 authoring contract ↗</a></p>
        </div>
        <div class="code-panel">
          <div class="code-label">repository layout</div>
          <pre><code>src/&lt;family&gt;/&lt;package&gt;/&lt;version&gt;/
catalog/&lt;family&gt;/&lt;package&gt;/&lt;version&gt;.json

# 例如
src/skills/example-workflow/0.1.0/
catalog/skills/example-workflow/0.1.0.json</code></pre>
        </div>
      </div>
      <div class="callout"><strong>不可变性：</strong>已经发布的版本不得修改。内容变化请创建新的 SemVer；不要用改写旧版本来修复 package。</div>
    </section>

    <section class="guide-section" id="permissions">
      <div class="section-heading">
        <p class="section-number">03 / PERMISSION REVIEW</p>
        <h2>权限声明是 capability ceiling，不是自动授权。</h2>
        <p>所有 Plugin 从 <code>permissions: []</code> 开始。新增权限必须由实际 contribution 使用，并在 PR 中写清楚数据流、认证方式和副作用。</p>
      </div>
      <div class="principle-grid">
        <article class="principle-card"><span class="principle-index">01</span><h3>Workspace</h3><p>优先 read。只有明确、可复核的写入工作流才能申请 write，并说明读取或修改的文件类型。</p></article>
        <article class="principle-card"><span class="principle-index">02</span><h3>Network</h3><p>每项只写 exact host。说明发送的数据、服务提供方、认证方式和 retention 行为；token 不进入 package。</p></article>
        <article class="principle-card"><span class="principle-index">03</span><h3>Process</h3><p>executable 必须位于 package 内。说明输入、输出、子进程、网络行为和平台兼容性。</p></article>
      </div>
      <div class="callout"><strong>重点：</strong>签名只能证明来源和完整性，不能替代 prompt-injection review、代码审计或 runtime isolation。安装 package 也不会自动启动 server 或授予 workspace、network 权限。</div>
    </section>

    <section class="guide-section" id="verify">
      <div class="section-heading">
        <p class="section-number">04 / VERIFY</p>
        <h2>在提交前跑完同一组命令。</h2>
        <p>维护者和外部投稿都应先完成格式、测试、Clippy 与 Marketplace validator。外部投稿再检查 release history，确保没有覆盖已发布版本。</p>
      </div>
      <div class="verify-grid">
        <ul class="check-list">
          <li>格式检查通过：cargo fmt</li>
          <li>workspace tests 全部通过</li>
          <li>Clippy 以 warnings-as-errors 运行</li>
          <li>Marketplace schema 与 payload 校验通过</li>
          <li>外部投稿检查 origin/main 的 release history</li>
        </ul>
        <div class="code-panel">
          <div class="code-label">required checks</div>
          <pre><code>cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .

# 外部投稿
cargo run --locked -p marketplace-tool -- check-history . origin/main</code></pre>
        </div>
      </div>
    </section>

    <section class="guide-section" id="pr">
      <div class="section-heading">
        <p class="section-number">05 / PULL REQUEST</p>
        <h2>让 PR 本身成为审查入口。</h2>
        <p>第三方 package、Skill、Theme，以及 publisher、revocation、trust root 等安全边界变化，都走 PR 和独立审查。</p>
      </div>
      <div class="pr-card">
        <div>
          <h3>准备好后，打开 GitHub Compare</h3>
          <p>PR 描述请列出 capabilities、任何 executable 或 network side effect、consumer adapters、验证结果，以及版本不可变性声明。推荐标题：<code>package(example/code-review): publish 1.0.0</code></p>
          <div class="pr-links">
            <a class="inline-link" href="https://github.com/chogng/marketplace/blob/main/CONTRIBUTING.md" target="_blank" rel="noopener noreferrer">查看投稿规范 ↗</a>
            <a class="inline-link" href="https://github.com/chogng/marketplace/blob/main/policy/permissions.md" target="_blank" rel="noopener noreferrer">查看权限政策 ↗</a>
          </div>
        </div>
        <a class="primary-action" href="https://github.com/chogng/marketplace/compare" target="_blank" rel="noopener noreferrer">创建 PR ↗</a>
      </div>
    </section>
  </main>

  <footer class="shell site-footer">
    <span>Schema 2 投稿指南与仓库 authoring contract 同步发布。</span>
    <div class="footer-stack">
      <div class="preference-control">
        <span>主题</span>
        <span class="preference-menu" data-theme-menu>
          <button class="preference-trigger" id="theme-switch" type="button" aria-haspopup="listbox" aria-expanded="false" aria-controls="theme-options" aria-label="主题">
            <span data-theme-label>跟随系统</span>
            <span class="preference-chevron" aria-hidden="true">⌄</span>
          </button>
          <span class="preference-options" id="theme-options" role="listbox" aria-label="主题选项">
            <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="system" aria-selected="true">跟随系统</button>
            <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="light" aria-selected="false">浅色</button>
            <button class="preference-option" type="button" role="option" data-theme-option data-theme-value="dark" aria-selected="false">深色</button>
          </span>
        </span>
      </div>
      <div class="footer-links">
        <a href="../">Marketplace 目录</a>
        <a href="https://github.com/chogng/marketplace/blob/main/CONTRIBUTING.md" target="_blank" rel="noopener noreferrer">CONTRIBUTING.md ↗</a>
      </div>
    </div>
  </footer>

  <script>
    (() => {
      const themeSwitch = document.querySelector('#theme-switch');
      const themeMenu = document.querySelector('[data-theme-menu]');
      const themeOptions = [...themeMenu.querySelectorAll('[data-theme-option]')];
      const themeValue = themeSwitch.querySelector('[data-theme-label]');

      const syncThemeMenu = (theme) => {
        const selectedOption = themeOptions.find((option) => option.dataset.themeValue === theme) || themeOptions[0];
        const selectedTheme = selectedOption.dataset.themeValue;
        themeSwitch.dataset.value = selectedTheme;
        themeValue.textContent = selectedOption.textContent.trim();
        themeOptions.forEach((option) => {
          option.setAttribute('aria-selected', String(option === selectedOption));
        });
      };

      const closeThemeMenu = (restoreFocus = false) => {
        themeMenu.classList.remove('is-open');
        themeSwitch.setAttribute('aria-expanded', 'false');
        if (restoreFocus) themeSwitch.focus();
      };

      const openThemeMenu = () => {
        themeMenu.classList.add('is-open');
        themeSwitch.setAttribute('aria-expanded', 'true');
      };

      const setTheme = (nextTheme, persist = true) => {
        const theme = ['system', 'light', 'dark'].includes(nextTheme) ? nextTheme : 'system';
        if (theme === 'system') delete document.documentElement.dataset.theme;
        else document.documentElement.dataset.theme = theme;
        syncThemeMenu(theme);
        if (persist) {
          try { localStorage.setItem('marketplace-theme', theme); } catch (_) {}
        }
      };

      const focusThemeOption = (index) => {
        themeOptions[(index + themeOptions.length) % themeOptions.length].focus();
      };

      themeSwitch.addEventListener('click', () => {
        if (themeMenu.classList.contains('is-open')) closeThemeMenu();
        else openThemeMenu();
      });
      themeSwitch.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          closeThemeMenu(true);
        } else if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          openThemeMenu();
          focusThemeOption(0);
        } else if (event.key === 'ArrowUp') {
          event.preventDefault();
          openThemeMenu();
          focusThemeOption(-1);
        }
      });
      themeOptions.forEach((option, index) => {
        option.addEventListener('click', () => {
          setTheme(option.dataset.themeValue);
          closeThemeMenu(true);
        });
        option.addEventListener('keydown', (event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault();
            focusThemeOption(index + 1);
          } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            focusThemeOption(index - 1);
          } else if (event.key === 'Escape') {
            event.preventDefault();
            closeThemeMenu(true);
          } else if (event.key === 'Tab') {
            closeThemeMenu();
          }
        });
      });
      document.addEventListener('click', (event) => {
        if (!themeMenu.contains(event.target)) closeThemeMenu();
      });

      let storedTheme = 'system';
      try { storedTheme = localStorage.getItem('marketplace-theme') || 'system'; } catch (_) {}
      setTheme(storedTheme, false);
    })();
  </script>
</body>
</html>
"###;

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    use super::PackageCardDisplay;
    use super::card_display_name;
    use super::contribution_bytes;
    use super::homepage_bytes;
    use super::homepage_bytes_with_display;
    use crate::model::PackageManifest;
    use crate::validate::Submission;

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
    fn homepage_lists_downloadable_packages_and_escapes_catalog_text() {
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
        let submissions = [Submission {
            root: PathBuf::new(),
            manifest,
        }];
        let bytes = homepage_bytes(&submissions);
        let page = String::from_utf8(bytes).unwrap();

        assert!(page.contains("Review &lt;script&gt;"));
        assert!(page.contains("Checks changes &amp; tests."));
        assert!(page.contains("data-package-description=\"Checks changes &amp; tests.\""));
        assert!(page.contains("class=\"modal-description\""));
        assert!(!page.contains("<p class=\"description\">"));
        assert!(!page.contains("Review <script>"));
        assert!(page.contains("<span class=\"icon-fallback\">RS</span>"));
        assert!(page.contains("class=\"package-icon icon-skill\""));
        assert!(page.contains("targets/packages/marketplace/review/1.2.3.zip"));
        assert!(page.contains("data-package-id=\"marketplace/review\""));
        assert!(page.contains("data-package-version=\"1.2.3\""));
        assert!(!page.contains("class=\"version\""));
        assert!(page.contains("data-package-capabilities=\"skill\""));
        assert!(!page.contains("class=\"package-id\""));
        assert!(!page.contains("class=\"capability-list\""));
        assert!(page.contains("data-release-tag=\"package-marketplace--review-v1.2.3\""));
        assert!(page.contains("data-release-asset=\"1.2.3.zip\""));
        assert!(page.contains("data-filter=\"skill\""));
        assert!(page.contains("data-open-package"));
        assert!(page.contains("class=\"card-main\""));
        assert!(page.contains("role=\"button\""));
        assert!(!page.contains("details-button"));
        assert!(!page.contains("data-i18n=\"trustMetadata\""));
        assert!(page.contains("id=\"package-modal\""));
        assert!(page.contains("id=\"package-modal-description\""));
        assert!(!page.contains("modal-package-id"));
        assert!(!page.contains("package-modal-id-fact"));
        assert!(!page.contains("packageIdLabel"));
        assert!(page.contains("showModal()"));
        assert!(page.contains("id=\"language-switch\""));
        assert!(page.contains("id=\"theme-switch\""));
        assert!(page.contains("marketplace-theme"));
        assert!(page.contains("class=\"reset-downloads\""));
        assert!(page.contains("actions/workflows/publish.yml"));
        assert!(page.contains("data-reset-ref=\"marketplace/review@1.2.3\""));
        assert!(page.contains("api.github.com/repos/chogng/marketplace/releases"));

        let display = BTreeMap::from([(
            "marketplace/review@1.2.3".to_owned(),
            PackageCardDisplay {
                show_download_count: false,
                external_url: Some("https://example.com/review".to_owned()),
            },
        )]);
        let hidden_page =
            String::from_utf8(homepage_bytes_with_display(&submissions, &display)).unwrap();
        assert!(hidden_page.contains("data-download-count hidden"));
        assert!(hidden_page.contains(
            "class=\"source-badge source-link\" href=\"https://example.com/review\" target=\"_blank\""
        ));
        assert!(!hidden_page.contains("class=\"external-link\""));
    }

    #[test]
    fn contribution_page_exposes_the_submission_review_path() {
        let page = String::from_utf8(contribution_bytes()).unwrap();

        assert!(page.contains("Schema 2"));
        assert!(page.contains("href=\"#layout\""));
        assert!(page.contains("id=\"permissions\""));
        assert!(page.contains("cargo run --locked -p marketplace-tool -- validate ."));
        assert!(page.contains("github.com/chogng/marketplace/compare"));
        assert!(!page.contains("信任元数据"));
    }

    #[test]
    fn package_initials_handles_words_and_camel_case_names() {
        assert_eq!(super::package_initials("GitHub"), "GH");
        assert_eq!(super::package_initials("TypeScript"), "TS");
        assert_eq!(super::package_initials("Code review"), "CR");
        assert_eq!(super::package_initials("Linear"), "L");
    }

    #[test]
    fn package_icons_use_known_brand_marks_and_keep_initials_as_fallbacks() {
        let branded = super::package_icon("marketplace/github", "plugin", "GH");
        assert!(branded.contains("class=\"package-icon has-brand icon-plugin\""));
        assert!(branded.contains("simple-icons@16.21.0/icons/github.svg"));
        assert!(branded.contains("class=\"icon-fallback\">GH</span>"));

        let generic = super::package_icon("marketplace/review", "skill", "R");
        assert!(generic.contains("class=\"package-icon icon-skill\""));
        assert!(!generic.contains("brand-logo"));
    }
}
