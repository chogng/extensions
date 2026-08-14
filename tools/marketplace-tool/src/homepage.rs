use std::collections::BTreeMap;
use std::collections::BTreeSet;
use std::fmt::Write as _;
use std::fs;
use std::path::Path;

use serde::Deserialize;

use crate::model::PackageType;
use crate::validate::Submission;

pub(crate) const HOMEPAGE_FILE: &str = "index.html";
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
    .map_err(|error| format!("{} cannot be written: {error}", path.display()))
}

#[cfg(test)]
pub(crate) fn homepage_bytes(submissions: &[Submission]) -> Vec<u8> {
    homepage_bytes_with_display(submissions, &BTreeMap::new())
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
    Ok(config.packages)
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
        let initials = package_initials(&manifest.display_name);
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
        let publisher = manifest.id.publisher();
        write!(
            cards,
            r#"<article class="package-card" data-package data-type="{package_type}" data-source="{source}" data-search="{search_text}" data-release-tag="{release_tag}" data-release-asset="{release_asset}">
  <div class="card-topline">
    <span class="type-badge type-{package_type}" data-i18n="type-{package_type}">{type_label}</span>
    <span class="source-badge" data-i18n="source-{source}">{source_label}</span>
  </div>
  <div class="package-identity">
    {icon}
    <div class="identity-copy">
      <div class="card-heading">
        <h2>{display_name}</h2>
        <span class="version">v{version}</span>
      </div>
      <p class="package-id">{id}</p>
    </div>
  </div>
  <p class="description">{description}</p>
  <div class="package-facts">
    <span data-capability-count="{capability_count}">{capability_count} capabilit{capability_suffix}</span>
    {language_summary}
    <span>{license}</span>
    <span class="download-count" data-download-count{download_count_hidden}>— downloads</span>
  </div>
  <p class="capability-list">{capability_summary}</p>
  <div class="card-actions">
    <a class="download" data-download-link href="targets/packages/{id}/{version}.zip"><span data-i18n="downloadZip">Download .zip</span> <span aria-hidden="true">↓</span></a>
    <a class="metadata-link" href="metadata/publishers/{publisher}.json" data-i18n="signedMetadata">Signed metadata</a>
    <button class="reset-count" type="button" data-reset-download data-reset-ref="{package_reference}"{download_count_hidden} data-i18n="resetCount">Reset count ↗</button>
  </div>
</article>
"#,
            search_text = escape_html(&search_text),
            display_name = escape_html(&manifest.display_name),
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
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 16px;
    }

    .package-card {
      display: flex;
      min-height: 370px;
      padding: 24px;
      flex-direction: column;
      border: 1px solid var(--line);
      border-radius: 18px;
      background: var(--card);
      transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    }

    .package-card:hover {
      border-color: rgba(12, 96, 64, 0.38);
      box-shadow: var(--shadow);
      transform: translateY(-3px);
    }

    .package-card[hidden] { display: none; }

    .card-topline, .package-identity, .card-heading, .package-facts, .card-actions {
      display: flex;
      align-items: center;
    }

    .card-topline { justify-content: space-between; gap: 12px; }

    .type-badge, .source-badge {
      font-size: 11px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }

    .type-badge {
      padding: 6px 8px;
      border-radius: 7px;
      color: var(--green);
      background: rgba(12, 96, 64, 0.09);
    }

    .type-language { color: var(--blue); background: rgba(60, 111, 145, 0.1); }
    .type-mcp { color: var(--purple); background: rgba(118, 89, 135, 0.1); }
    .type-theme { color: var(--orange); background: rgba(217, 111, 50, 0.1); }
    .type-skill { color: var(--gold); background: rgba(162, 118, 24, 0.1); }

    .source-badge { color: var(--subtle); }

    .package-identity {
      gap: 15px;
      margin-top: 22px;
    }

    .package-icon {
      position: relative;
      display: grid;
      width: 58px;
      height: 58px;
      flex: 0 0 58px;
      place-items: center;
      overflow: hidden;
      color: #fff;
      border: 1px solid rgba(255, 255, 255, 0.42);
      border-radius: 16px;
      background: linear-gradient(145deg, #197a55, var(--green-dark));
      box-shadow: 0 8px 18px rgba(12, 96, 64, 0.17), inset 0 1px 0 rgba(255, 255, 255, 0.22);
      font-size: 18px;
      font-weight: 850;
      letter-spacing: -0.04em;
      isolation: isolate;
    }

    .package-icon::before {
      content: "";
      position: absolute;
      width: 35px;
      height: 35px;
      right: -13px;
      top: -14px;
      border: 9px solid rgba(255, 255, 255, 0.16);
      border-radius: 50%;
      z-index: -1;
    }

    .package-icon i {
      position: absolute;
      width: 11px;
      height: 11px;
      right: 7px;
      bottom: 7px;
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
      width: 31px;
      height: 31px;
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

    .identity-copy { min-width: 0; flex: 1; }

    .card-heading {
      justify-content: space-between;
      gap: 12px;
    }

    .card-heading h2 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: 27px;
      font-weight: 500;
      letter-spacing: -0.03em;
      line-height: 1.08;
    }

    .version {
      flex: 0 0 auto;
      color: var(--muted);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
    }

    .package-id {
      margin: 9px 0 0;
      color: var(--faint);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
    }

    .description {
      margin: 22px 0;
      color: var(--secondary);
      font-size: 14px;
      line-height: 1.58;
    }

    .package-facts {
      gap: 8px;
      flex-wrap: wrap;
      margin-top: auto;
    }

    .package-facts span {
      color: var(--muted);
      font-size: 11px;
    }

    .package-facts span + span::before {
      content: "·";
      margin-right: 8px;
      color: var(--subtle);
    }

    .download-count[data-state="ready"] { color: var(--green); }

    .capability-list {
      margin: 8px 0 19px;
      color: var(--subtle);
      font-size: 11px;
      text-transform: lowercase;
    }

    .card-actions {
      gap: 15px;
      padding-top: 18px;
      border-top: 1px solid var(--action-line);
    }

    .card-actions :is(a, button) {
      font-size: 12px;
      font-weight: 750;
      text-decoration: none;
    }

    .download { color: var(--green); }
    .download span { margin-left: 3px; }
    .metadata-link { color: var(--subtle); }
    .reset-count {
      padding: 0;
      color: var(--subtle);
      border: 0;
      background: transparent;
      cursor: pointer;
    }
    .card-actions :is(a, button):hover { text-decoration: underline; text-underline-offset: 3px; }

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

    .preference-control select {
      min-width: 112px;
      height: 36px;
      padding: 0 32px 0 11px;
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 9px;
      background: var(--surface);
      outline: none;
    }

    .preference-control select:focus {
      border-color: var(--green);
      box-shadow: 0 0 0 3px rgba(12, 96, 64, 0.12);
    }

    @media (max-width: 900px) {
      .hero { grid-template-columns: 1fr; gap: 38px; padding-top: 68px; }
      .registry-note { max-width: 420px; }
      .package-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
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
      .package-grid { grid-template-columns: 1fr; }
      .package-card { min-height: 340px; }
      .site-footer { align-items: stretch; flex-direction: column; }
      .footer-stack { align-items: stretch; }
      .footer-preferences { justify-content: flex-start; }
    }

    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .package-card { transition: none; }
    }
  </style>
</head>
<body>
  <header class="shell">
    <nav class="site-nav" aria-label="Primary navigation" data-i18n-aria="primaryNavigation">
      <a class="wordmark" href="./" aria-label="Marketplace home"><span class="mark" aria-hidden="true"></span>Marketplace</a>
      <div class="nav-links">
        <a href="metadata/timestamp.json" data-i18n="trustMetadata">Trust metadata</a>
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

  <footer class="shell site-footer">
    <span data-i18n="footerCopy">Published with independently verifiable TUF metadata. Published versions cannot be overwritten.</span>
    <div class="footer-stack">
      <div class="footer-preferences">
        <label class="preference-control">
          <span data-i18n="languageLabel">Language</span>
          <select id="language-switch" aria-label="Language" data-i18n-aria="languageLabel">
            <option value="en">English</option>
            <option value="zh">中文</option>
          </select>
        </label>
        <label class="preference-control">
          <span data-i18n="themeLabel">Theme</span>
          <select id="theme-switch" aria-label="Theme" data-i18n-aria="themeLabel">
            <option value="system" data-i18n="themeSystem">System</option>
            <option value="light" data-i18n="themeLight">Light</option>
            <option value="dark" data-i18n="themeDark">Dark</option>
          </select>
        </label>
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
      const themeSwitch = document.querySelector('#theme-switch');
      const resetButtons = [...document.querySelectorAll('[data-reset-download]')];
      const resetWorkflow = 'https://github.com/chogng/marketplace/actions/workflows/publish.yml';
      const translations = {
        en: {
          title: 'Marketplace — signed packages for compatible hosts',
          primaryNavigation: 'Primary navigation',
          trustMetadata: 'Trust metadata',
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
          themeLabel: 'Theme',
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
          signedMetadata: 'Signed metadata',
          resetCount: 'Reset count ↗'
        },
        zh: {
          title: 'Marketplace — 经过签名验证的软件包目录',
          primaryNavigation: '主导航',
          trustMetadata: '信任元数据',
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
          themeLabel: '主题',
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
          signedMetadata: '签名元数据',
          resetCount: '重置计数 ↗'
        }
      };
      let language = document.documentElement.lang === 'zh' ? 'zh' : 'en';
      let selectedType = 'all';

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
        languageSwitch.value = language;
        resetButtons.forEach((button) => {
          const reference = button.dataset.resetRef;
          button.setAttribute('aria-label', language === 'zh'
            ? `重置 ${reference} 的下载量`
            : `Reset the download count for ${reference}`);
        });
        try { localStorage.setItem('marketplace-language', language); } catch (_) {}
        localizeCardCounts();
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
      resetButtons.forEach((button) => {
        button.addEventListener('click', () => {
          if (navigator.clipboard?.writeText) {
            navigator.clipboard.writeText(button.dataset.resetRef).catch(() => {});
          }
          window.open(resetWorkflow, '_blank', 'noopener,noreferrer');
        });
      });
      languageSwitch.addEventListener('change', () => applyLanguage(languageSwitch.value));
      themeSwitch.addEventListener('change', () => {
        const theme = themeSwitch.value;
        if (theme === 'system') delete document.documentElement.dataset.theme;
        else document.documentElement.dataset.theme = theme;
        try { localStorage.setItem('marketplace-theme', theme); } catch (_) {}
      });

      let storedTheme = 'system';
      try { storedTheme = localStorage.getItem('marketplace-theme') || 'system'; } catch (_) {}
      themeSwitch.value = ['light', 'dark'].includes(storedTheme) ? storedTheme : 'system';
      applyLanguage(language);
      hydrateDownloads();
    })();
  </script>
</body>
</html>
"##;

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    use super::PackageCardDisplay;
    use super::homepage_bytes;
    use super::homepage_bytes_with_display;
    use crate::model::PackageManifest;
    use crate::validate::Submission;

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
        assert!(!page.contains("Review <script>"));
        assert!(page.contains("<span class=\"icon-fallback\">RS</span>"));
        assert!(page.contains("class=\"package-icon icon-skill\""));
        assert!(page.contains("targets/packages/marketplace/review/1.2.3.zip"));
        assert!(page.contains("data-release-tag=\"package-marketplace--review-v1.2.3\""));
        assert!(page.contains("data-release-asset=\"1.2.3.zip\""));
        assert!(page.contains("data-filter=\"skill\""));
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
            },
        )]);
        let hidden_page =
            String::from_utf8(homepage_bytes_with_display(&submissions, &display)).unwrap();
        assert!(hidden_page.contains("data-download-count hidden"));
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
