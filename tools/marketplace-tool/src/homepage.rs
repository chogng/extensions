use std::fmt::Write as _;
use std::fs;
use std::path::Path;

use crate::model::PackageType;
use crate::validate::Submission;

pub(crate) const HOMEPAGE_FILE: &str = "index.html";

const PACKAGE_TYPES: [(PackageType, &str); 5] = [
    (PackageType::Plugin, "Plugins"),
    (PackageType::Skill, "Skills"),
    (PackageType::Mcp, "MCP servers"),
    (PackageType::Language, "Languages"),
    (PackageType::Theme, "Themes"),
];

pub(crate) fn write_homepage(
    submissions: &[Submission],
    distribution_root: &Path,
) -> Result<(), String> {
    let path = distribution_root.join(HOMEPAGE_FILE);
    fs::write(&path, homepage_bytes(submissions))
        .map_err(|error| format!("{} cannot be written: {error}", path.display()))
}

pub(crate) fn homepage_bytes(submissions: &[Submission]) -> Vec<u8> {
    let filters = package_filters(submissions);
    let cards = package_cards(submissions);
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

fn package_filters(submissions: &[Submission]) -> String {
    let mut filters = format!(
        "<button class=\"filter is-active\" type=\"button\" data-filter=\"all\" aria-pressed=\"true\">All <span>{}</span></button>",
        submissions.len()
    );
    for (package_type, label) in PACKAGE_TYPES {
        let count = submissions
            .iter()
            .filter(|submission| submission.manifest.package_type == package_type)
            .count();
        write!(
            filters,
            "<button class=\"filter\" type=\"button\" data-filter=\"{package_type}\" aria-pressed=\"false\">{label} <span>{count}</span></button>"
        )
        .expect("writing to a String cannot fail");
    }
    filters
}

fn package_cards(submissions: &[Submission]) -> String {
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
                "<span>{} language{}</span>",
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
            r#"<article class="package-card" data-package data-type="{package_type}" data-source="{source}" data-search="{search_text}">
  <div class="card-topline">
    <span class="type-badge type-{package_type}">{type_label}</span>
    <span class="source-badge">{source_label}</span>
  </div>
  <div class="card-heading">
    <h2>{display_name}</h2>
    <span class="version">v{version}</span>
  </div>
  <p class="package-id">{id}</p>
  <p class="description">{description}</p>
  <div class="package-facts">
    <span>{capability_count} capabilit{capability_suffix}</span>
    {language_summary}
    <span>{license}</span>
  </div>
  <p class="capability-list">{capability_summary}</p>
  <div class="card-actions">
    <a class="download" href="targets/packages/{id}/{version}.zip">Download .zip <span aria-hidden="true">↓</span></a>
    <a class="metadata-link" href="metadata/publishers/{publisher}.json">Signed metadata</a>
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
  <meta name="color-scheme" content="light">
  <title>Marketplace — signed packages for compatible hosts</title>
  <style>
    :root {
      --paper: #f2f0e8;
      --surface: #fbfaf5;
      --ink: #13271f;
      --muted: #68736d;
      --line: #d6d8ce;
      --green: #0c6040;
      --green-dark: #08452f;
      --orange: #d96f32;
      --blue: #3c6f91;
      --purple: #765987;
      --gold: #a27618;
      --shadow: 0 14px 36px rgba(27, 48, 38, 0.08);
    }

    * { box-sizing: border-box; }

    html { scroll-behavior: smooth; }

    body {
      margin: 0;
      color: var(--ink);
      background:
        radial-gradient(circle at 88% 3%, rgba(217, 111, 50, 0.14), transparent 24rem),
        linear-gradient(180deg, #f7f5ee 0, var(--paper) 32rem);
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
      border-bottom: 1px solid rgba(19, 39, 31, 0.12);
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
      color: #52615a;
      font-size: clamp(17px, 2vw, 21px);
      line-height: 1.55;
    }

    .registry-note {
      position: relative;
      padding: 26px;
      overflow: hidden;
      border: 1px solid rgba(12, 96, 64, 0.18);
      border-radius: 22px;
      background: rgba(251, 250, 245, 0.76);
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
      border-top: 1px solid rgba(19, 39, 31, 0.16);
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
      color: #52615a;
      border: 1px solid var(--line);
      border-radius: 999px;
      background: rgba(251, 250, 245, 0.7);
      cursor: pointer;
    }

    .filter span { margin-left: 4px; color: #8c9690; }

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
      background: rgba(251, 250, 245, 0.86);
      transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    }

    .package-card:hover {
      border-color: rgba(12, 96, 64, 0.38);
      box-shadow: var(--shadow);
      transform: translateY(-3px);
    }

    .package-card[hidden] { display: none; }

    .card-topline, .card-heading, .package-facts, .card-actions {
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

    .source-badge { color: #829088; }

    .card-heading {
      justify-content: space-between;
      gap: 12px;
      margin-top: 24px;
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
      color: #8b948f;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
    }

    .description {
      margin: 22px 0;
      color: #52615a;
      font-size: 14px;
      line-height: 1.58;
    }

    .package-facts {
      gap: 8px;
      flex-wrap: wrap;
      margin-top: auto;
    }

    .package-facts span {
      color: #6d7973;
      font-size: 11px;
    }

    .package-facts span + span::before {
      content: "·";
      margin-right: 8px;
      color: #a4aaa6;
    }

    .capability-list {
      margin: 8px 0 19px;
      color: #839089;
      font-size: 11px;
      text-transform: lowercase;
    }

    .card-actions {
      gap: 15px;
      padding-top: 18px;
      border-top: 1px solid #e1e2d9;
    }

    .card-actions a {
      font-size: 12px;
      font-weight: 750;
      text-decoration: none;
    }

    .download { color: var(--green); }
    .download span { margin-left: 3px; }
    .metadata-link { color: #78857e; }
    .card-actions a:hover { text-decoration: underline; text-underline-offset: 3px; }

    .empty-state {
      display: none;
      padding: 64px 24px;
      color: var(--muted);
      border: 1px dashed #bdc4bd;
      border-radius: 18px;
      text-align: center;
    }

    .empty-state.is-visible { display: block; }

    .site-footer {
      display: flex;
      justify-content: space-between;
      gap: 30px;
      padding: 32px 0 46px;
      color: var(--muted);
      border-top: 1px solid rgba(19, 39, 31, 0.16);
      font-size: 12px;
    }

    .footer-links { display: flex; gap: 18px; flex-wrap: wrap; }
    .footer-links a { text-underline-offset: 3px; }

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
      .site-footer { flex-direction: column; }
    }

    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .package-card { transition: none; }
    }
  </style>
</head>
<body>
  <header class="shell">
    <nav class="site-nav" aria-label="Primary navigation">
      <a class="wordmark" href="./" aria-label="Marketplace home"><span class="mark" aria-hidden="true"></span>Marketplace</a>
      <div class="nav-links">
        <a href="metadata/timestamp.json">Trust metadata</a>
        <a href="https://github.com/chogng/marketplace">GitHub ↗</a>
      </div>
    </nav>
    <div class="hero">
      <div>
        <p class="eyebrow"><span class="live-dot" aria-hidden="true"></span>Signed package registry</p>
        <h1>Useful parts,<br>ready to plug in.</h1>
        <p class="hero-copy">Browse product integrations, reusable workflows, language tooling, MCP servers, and themes. Every package is validated, versioned, and published with signed metadata.</p>
      </div>
      <aside class="registry-note" aria-label="Registry summary">
        <strong>{{PACKAGE_COUNT}}</strong>
        <span>immutable packages across five capability families</span>
        <span class="secondary-stat"><b>{{OFFICIAL_COUNT}}</b> official packages, with provenance shown on every entry</span>
      </aside>
    </div>
  </header>

  <main class="shell catalog-section" id="catalog">
    <div class="catalog-heading">
      <h2>Explore the catalog</h2>
      <p class="result-count" aria-live="polite"><span id="visible-count">{{PACKAGE_COUNT}}</span> packages shown</p>
    </div>
    <div class="controls" role="search">
      <label class="search-wrap">
        <input class="search-input" id="package-search" type="search" placeholder="Search names, descriptions, and capabilities…" autocomplete="off" aria-label="Search packages">
      </label>
      <select class="source-select" id="source-filter" aria-label="Filter by package source">
        <option value="all">All sources</option>
        <option value="official">Official</option>
        <option value="thirdParty">Third party</option>
      </select>
    </div>
    <div class="filters" aria-label="Filter by package type">
      {{PACKAGE_FILTERS}}
    </div>
    <section class="package-grid" aria-label="Marketplace packages">
      {{PACKAGE_CARDS}}
    </section>
    <div class="empty-state" id="empty-state">No packages match those filters. Try a broader search.</div>
  </main>

  <footer class="shell site-footer">
    <span>Published from immutable source with independently verifiable TUF metadata.</span>
    <div class="footer-links">
      <a href="metadata/timestamp.json">Timestamp</a>
      <a href="metadata/snapshot.json">Snapshot</a>
      <a href="metadata/targets.json">Targets</a>
      <a href="targets/marketplace/languages/index.json">Language index</a>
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
      let selectedType = 'all';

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
        count.textContent = visible;
        empty.classList.toggle('is-visible', visible === 0);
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
    })();
  </script>
</body>
</html>
"##;

#[cfg(test)]
mod tests {
    use std::path::PathBuf;

    use super::homepage_bytes;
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
        let bytes = homepage_bytes(&[Submission {
            root: PathBuf::new(),
            manifest,
        }]);
        let page = String::from_utf8(bytes).unwrap();

        assert!(page.contains("Review &lt;script&gt;"));
        assert!(page.contains("Checks changes &amp; tests."));
        assert!(!page.contains("Review <script>"));
        assert!(page.contains("targets/packages/marketplace/review/1.2.3.zip"));
        assert!(page.contains("data-filter=\"skill\""));
    }
}
