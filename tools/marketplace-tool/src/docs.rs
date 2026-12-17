//! Render the same Markdown for local previews, signed distribution builds and verification.
use pulldown_cmark::{Event, HeadingLevel, Options, Parser, Tag, TagEnd, html};
use std::collections::BTreeMap;
use url::Url;

struct Guide {
    slug: &'static str,
    path: &'static str,
    markdown: &'static str,
}

macro_rules! guide {
    ($slug:literal, $path:literal) => {
        Guide {
            slug: $slug,
            path: $path,
            markdown: include_str!(concat!("../../../", $path)),
        }
    };
}

const GUIDES: &[Guide] = &[
    guide!("plugin", "templates/plugin/README.md"),
    guide!("skill", "templates/skill/README.md"),
    guide!("mcp", "templates/plugin/mcp.md"),
    guide!("contributing", "CONTRIBUTING.md"),
];

fn escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

// Keep navigation relative so the same files work under a GitHub Pages project prefix.
fn link(base: &Url, href: &str) -> Result<String, String> {
    if href.starts_with('#') {
        return Ok(href.to_owned());
    }
    let url = base.join(href).map_err(|e| e.to_string())?;
    if url.scheme() != "https" {
        return Err(format!("unsupported documentation link: {href}"));
    }
    if url.origin() != base.origin() {
        return Ok(url.to_string());
    }
    let path = url.path().trim_start_matches('/');
    if let Some(guide) = GUIDES.iter().find(|g| g.path == path) {
        let fragment = url.fragment().map(|s| format!("#{s}")).unwrap_or_default();
        return Ok(format!("../{}/{fragment}", guide.slug));
    }
    let kind = if path.ends_with('/') { "tree" } else { "blob" };
    Ok(format!(
        "https://github.com/chogng/extensions/{kind}/main{}",
        &url[url::Position::BeforePath..]
    ))
}

struct Article {
    title: String,
    toc: String,
    body: String,
}

fn render(guide: &Guide) -> Result<Article, String> {
    let base = Url::parse(&format!("https://repo.invalid/{}", guide.path)).unwrap();
    let mut events: Vec<_> = Parser::new_ext(guide.markdown, Options::ENABLE_TABLES).collect();
    let mut title = String::new();
    let mut toc = String::new();
    let mut ids = std::collections::BTreeSet::new();
    let mut heading_start = 0;
    let mut heading = String::new();
    let mut in_heading = false;
    for i in 0..events.len() {
        match &mut events[i] {
            Event::Start(Tag::Heading { .. }) => {
                heading_start = i;
                heading.clear();
                in_heading = true;
            }
            Event::Text(t) | Event::Code(t) if in_heading => heading.push_str(t),
            Event::End(TagEnd::Heading(level)) => {
                in_heading = false;
                let level = *level;
                let slug: String = heading
                    .to_lowercase()
                    .chars()
                    .filter(|c| c.is_alphanumeric() || matches!(c, ' ' | '-' | '_'))
                    .map(|c| if c == ' ' { '-' } else { c })
                    .collect();
                if slug.is_empty() || !ids.insert(slug.clone()) {
                    return Err(format!(
                        "invalid or duplicate heading in {}: {heading}",
                        guide.path
                    ));
                }
                if let Event::Start(Tag::Heading { id, .. }) = &mut events[heading_start] {
                    *id = Some(slug.clone().into());
                }
                let label = escape(&heading);
                if level == HeadingLevel::H1 {
                    title = label;
                } else if level <= HeadingLevel::H3 {
                    toc.push_str(&format!(
                        "<a class=\"{level}\" href=\"#{slug}\">{label}</a>"
                    ));
                }
            }
            Event::Start(Tag::Link { dest_url, .. }) => *dest_url = link(&base, dest_url)?.into(),
            Event::Html(raw) | Event::InlineHtml(raw) => events[i] = Event::Text(raw.clone()),
            Event::Start(Tag::Image { .. }) => {
                return Err(format!("unsupported embedded image in {}", guide.path));
            }
            _ => {}
        }
    }
    if title.is_empty() {
        return Err(format!("missing title in {}", guide.path));
    }
    let mut body = String::new();
    html::push_html(&mut body, events.into_iter());
    Ok(Article { title, toc, body })
}

pub(crate) fn pages() -> Result<BTreeMap<String, String>, String> {
    let articles = GUIDES.iter().map(render).collect::<Result<Vec<_>, _>>()?;
    let mut pages = BTreeMap::new();
    pages.insert("docs/index.html".into(), r#"<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=plugin/"><title>开发文档</title><a href="plugin/">开发文档</a>"#.into());
    for (i, guide) in GUIDES.iter().enumerate() {
        let mut nav = String::new();
        let mut pager = String::new();
        for (j, other) in GUIDES.iter().enumerate() {
            let current = if i == j { " aria-current=\"page\"" } else { "" };
            let href = format!("../{}/", other.slug);
            let title = &articles[j].title;
            nav.push_str(&format!("<a href=\"{href}\"{current}>{title}</a>"));
            if i.abs_diff(j) == 1 {
                let (rel, label) = if j < i {
                    ("prev", "← 上一篇")
                } else {
                    ("next", "下一篇 →")
                };
                pager.push_str(&format!(
                    "<a rel=\"{rel}\" href=\"{href}\"><small>{label}</small>{title}</a>"
                ));
            }
        }
        let article = &articles[i];
        let page = include_str!("../../../site/docs.html")
            .replace("{{title}}", &article.title)
            .replace("{{source}}", guide.path)
            .replace("{{nav}}", &nav)
            .replace("{{toc}}", &article.toc)
            .replace("{{pager}}", &pager)
            .replace("{{body}}", &article.body);
        pages.insert(format!("docs/{}/index.html", guide.slug), page);
    }
    Ok(pages)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guides_render_markdown_and_resolve_links_under_a_project_prefix() {
        let files = pages().unwrap();
        let plugin = &files["docs/plugin/index.html"];
        assert!(plugin.contains("<table>"));
        assert!(plugin.contains("class=\"language-json\""));
        assert!(plugin.contains("href=\"../skill/\""));
        assert!(plugin.contains("href=\"../mcp/\""));
        assert!(plugin.contains("href=\"../contributing/#"));
        assert!(plugin.contains(
            "github.com/chogng/extensions/blob/main/templates/plugin/package/plugin.json"
        ));
        assert!(plugin.contains("id=\"远程-mcp\""));
        for guide in GUIDES {
            let page = &files[&format!("docs/{}/index.html", guide.slug)];
            assert_eq!(page.matches("aria-current=\"page\"").count(), 1);
            assert!(!page.contains("{{body}}"));
        }
    }

    #[test]
    fn raw_markup_is_inert_and_script_links_are_rejected() {
        let mut guide = Guide {
            slug: "test",
            path: "test.md",
            markdown: "# Test\n\n<script>alert(1)</script>",
        };
        assert!(render(&guide).unwrap().body.contains("&lt;script&gt;"));
        guide.markdown = "# Test\n\n[unsafe](javascript:alert)";
        assert!(render(&guide).is_err());
    }
}
