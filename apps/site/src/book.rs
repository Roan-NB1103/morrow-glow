//! The handbook as the site needs it: pages in the order of `SUMMARY.md`,
//! with their HTML, headings and neighbours. The source is plain Markdown
//! that GitHub also shows, so links in it are relative `.md` paths.

use std::collections::HashMap;
use std::path::PathBuf;

use pulldown_cmark::{CodeBlockKind, CowStr, Event, HeadingLevel, Options, Parser, Tag, TagEnd};
use serde::{Deserialize, Serialize};

const REPOSITORY: &str = "https://github.com/Roan-NB1103/morrow-glow";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    Ja,
    En,
}

pub const LANGUAGES: [Language; 2] = [Language::Ja, Language::En];

impl Language {
    pub fn code(self) -> &'static str {
        match self {
            Self::Ja => "ja",
            Self::En => "en",
        }
    }

    pub fn other(self) -> Self {
        match self {
            Self::Ja => Self::En,
            Self::En => Self::Ja,
        }
    }

    /// The directory of the book's pages in this language.
    fn directory(self) -> PathBuf {
        handbook().join(self.code()).join("src")
    }
}

fn handbook() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../docs/handbook")
}

/// The directory of the book's pictures.
pub fn pictures() -> PathBuf {
    handbook().join("images")
}

/// Colors, fonts and the sign, shared with the web UI.
pub fn brand() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../brand")
}

/// A line of `SUMMARY.md`. A part has no page; a planned page no address.
#[derive(Debug, Clone, Serialize)]
pub struct Entry {
    pub title: String,
    pub path: Option<String>,
    pub part: bool,
    pub nested: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct Heading {
    pub id: String,
    pub text: String,
    pub nested: bool,
}

/// What the search looks through: the text below one heading.
#[derive(Debug, Clone, Serialize)]
pub struct Section {
    pub page: String,
    pub heading: String,
    pub address: String,
    pub text: String,
}

pub struct Page {
    pub path: String,
    pub title: String,
    pub description: String,
    pub html: String,
    pub headings: Vec<Heading>,
    pub sections: Vec<Section>,
    pub diagrams: bool,
    pub source: String,
}

pub fn address(language: Language, path: &str) -> String {
    format!("/{}/docs/{path}", language.code())
}

pub fn summary(language: Language) -> Result<Vec<Entry>, String> {
    let file = language.directory().join("SUMMARY.md");
    let text = std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    // The first heading is the title of the table of contents itself.
    Ok(text.lines().skip(1).filter_map(entry).collect())
}

fn entry(line: &str) -> Option<Entry> {
    if let Some(title) = line.strip_prefix("# ") {
        return Some(Entry {
            title: title.to_owned(),
            path: None,
            part: true,
            nested: false,
        });
    }
    let item = line.trim_start();
    let (title, rest) = item
        .strip_prefix("- ")
        .unwrap_or(item)
        .strip_prefix('[')?
        .split_once("](")?;
    let path = rest.strip_suffix(')')?.strip_suffix(".md");
    Some(Entry {
        title: title.to_owned(),
        path: path.map(str::to_owned),
        part: false,
        nested: item.len() < line.len(),
    })
}

/// The page at `path`, if the table of contents lists it.
pub fn page(language: Language, path: &str) -> Result<Option<Page>, String> {
    if !summary(language)?
        .iter()
        .any(|e| e.path.as_deref() == Some(path))
    {
        return Ok(None);
    }
    let file = language.directory().join(format!("{path}.md"));
    let text = std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    render(language, path, &text).map(Some)
}

/// The bytes of a file directly in `directory`.
pub fn file(directory: &std::path::Path, name: &str) -> Option<Vec<u8>> {
    let plain = name
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'));
    if !plain || name.starts_with('.') {
        return None;
    }
    std::fs::read(directory.join(name)).ok()
}

fn render(language: Language, path: &str, text: &str) -> Result<Page, String> {
    let options = Options::ENABLE_TABLES | Options::ENABLE_STRIKETHROUGH;
    let mut events: Vec<Event> = Parser::new_ext(text, options).collect();
    let mut page = Page {
        path: path.to_owned(),
        title: String::new(),
        description: String::new(),
        html: String::new(),
        headings: Vec::new(),
        sections: Vec::new(),
        diagrams: false,
        source: format!(
            "{REPOSITORY}/blob/main/docs/handbook/{}/src/{path}.md",
            language.code()
        ),
    };
    let mut ids: HashMap<String, usize> = HashMap::new();
    let mut diagram = false;
    for at in 0..events.len() {
        match &events[at] {
            Event::Start(Tag::Heading { level, .. }) => {
                let level = *level;
                let words = words(&events[at + 1..]);
                let id = unique(&mut ids, slug(&words));
                if let Event::Start(Tag::Heading { id: place, .. }) = &mut events[at] {
                    *place = Some(CowStr::from(id.clone()));
                }
                if level == HeadingLevel::H1 {
                    page.title.clone_from(&words);
                } else if level <= HeadingLevel::H3 {
                    page.headings.push(Heading {
                        id: id.clone(),
                        text: words.clone(),
                        nested: level == HeadingLevel::H3,
                    });
                }
                page.sections.push(Section {
                    page: page.title.clone(),
                    heading: words,
                    address: format!("{}#{id}", address(language, path)),
                    text: String::new(),
                });
            }
            Event::Start(Tag::CodeBlock(CodeBlockKind::Fenced(kind))) if &**kind == "mermaid" => {
                diagram = true;
                page.diagrams = true;
                events[at] = Event::Html("<pre class=\"mermaid\">".into());
            }
            Event::End(TagEnd::CodeBlock) if diagram => {
                diagram = false;
                events[at] = Event::Html("</pre>\n".into());
            }
            Event::Start(Tag::Link { dest_url, .. }) => {
                let to = target(language, path, dest_url)?;
                if let Event::Start(Tag::Link { dest_url, .. }) = &mut events[at] {
                    *dest_url = to.into();
                }
            }
            Event::Start(Tag::Image { dest_url, .. }) => {
                let to = target(language, path, dest_url)?;
                if let Event::Start(Tag::Image { dest_url, .. }) = &mut events[at] {
                    *dest_url = to.into();
                }
            }
            // The wide tables scroll inside their own box.
            Event::Text(words) | Event::Code(words) if !diagram => {
                if let Some(section) = page.sections.last_mut() {
                    section.text.push_str(words);
                    section.text.push(' ');
                }
            }
            _ => {}
        }
    }
    page.description = first_paragraph(&events);
    pulldown_cmark::html::push_html(&mut page.html, events.into_iter());
    page.html = page
        .html
        .replace("<table>", "<div class=\"table\"><table>")
        .replace("</table>", "</table></div>");
    Ok(page)
}

/// The text up to the end of the heading that `events` begin in.
fn words(events: &[Event]) -> String {
    plain(events, |e| matches!(e, Event::End(TagEnd::Heading(_))))
}

fn first_paragraph(events: &[Event]) -> String {
    let start = events
        .iter()
        .position(|e| matches!(e, Event::Start(Tag::Paragraph)));
    start.map_or_else(String::new, |at| {
        plain(&events[at..], |e| {
            matches!(e, Event::End(TagEnd::Paragraph))
        })
    })
}

fn plain(events: &[Event], end: impl Fn(&Event) -> bool) -> String {
    events
        .iter()
        .take_while(|e| !end(e))
        .filter_map(|e| match e {
            Event::Text(t) | Event::Code(t) => Some(&**t),
            Event::SoftBreak => Some(" "),
            _ => None,
        })
        .collect()
}

/// As GitHub makes them, so that a link to a heading works in both places.
fn slug(words: &str) -> String {
    words
        .trim()
        .to_lowercase()
        .chars()
        .filter_map(|c| match c {
            ' ' => Some('-'),
            c if c.is_alphanumeric() || c == '-' || c == '_' => Some(c),
            _ => None,
        })
        .collect()
}

fn unique(ids: &mut HashMap<String, usize>, slug: String) -> String {
    let seen = ids.entry(slug.clone()).or_default();
    *seen += 1;
    match *seen {
        1 => slug, // the first heading with these words
        n => format!("{slug}-{}", n - 1),
    }
}

/// The address on the site of a link in the page `from`.
fn target(language: Language, from: &str, link: &str) -> Result<String, String> {
    if link.starts_with('#') || link.contains("://") {
        return Ok(link.to_owned());
    }
    let (file, anchor) = match link.split_once('#') {
        Some((file, anchor)) => (file, format!("#{anchor}")),
        None => (link, String::new()),
    };
    let source = format!("{}/src/", language.code());
    let base = format!("{source}{from}");
    let mut parts: Vec<&str> = base.split('/').collect();
    parts.pop();
    for part in file.split('/') {
        match part {
            "." => {}
            ".." => {
                parts.pop();
            }
            part => parts.push(part),
        }
    }
    let path = parts.join("/");
    // The pictures are the same in both languages and lie beside them.
    if path.starts_with("images/") {
        return Ok(format!("/{path}"));
    }
    let page = path
        .strip_prefix(&source)
        .and_then(|p| p.strip_suffix(".md"))
        .ok_or_else(|| format!("{from}: the link {link} leaves the book"))?;
    Ok(format!("{}{anchor}", address(language, page)))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn of(text: &str) -> Page {
        render(Language::Ja, "learn/a", text).expect("rendered")
    }

    #[test]
    fn links_and_pictures_become_addresses_of_the_site() {
        let page =
            of("[a](b.md#x) [c](../guide/c.md) ![d](../../../images/d.png) [e](https://e.org/)");
        for part in [
            "href=\"/ja/docs/learn/b#x\"",
            "href=\"/ja/docs/guide/c\"",
            "src=\"/images/d.png\"",
            "href=\"https://e.org/\"",
        ] {
            assert!(page.html.contains(part), "{part} in {}", page.html);
        }
        assert!(render(Language::Ja, "a", "[x](../../secret.md)").is_err());
    }

    #[test]
    fn headings_have_ids_and_sections() {
        let page = of("# 題名\n\n最初。\n\n## 同じ\n\n本文\n\n## 同じ\n\n### `up` の使い方\n");
        assert_eq!(page.title, "題名");
        assert_eq!(page.description, "最初。");
        let ids: Vec<&str> = page.headings.iter().map(|h| h.id.as_str()).collect();
        assert_eq!(ids, ["同じ", "同じ-1", "up-の使い方"]);
        assert_eq!(page.sections[1].text.trim(), "同じ 本文");
    }

    #[test]
    fn a_diagram_keeps_its_source_escaped() {
        let page = of("```mermaid\nA -->|x| B[a<br/>b]\n```\n\n```sh\nls\n```\n");
        assert!(page.diagrams);
        assert!(
            page.html
                .contains("<pre class=\"mermaid\">A --&gt;|x| B[a&lt;br/&gt;b]")
        );
        assert!(page.html.contains("<code class=\"language-sh\">ls"));
    }

    #[test]
    fn the_table_of_contents_has_parts_pages_and_planned_pages() {
        assert!(entry("# Part").expect("part").part);
        let page = entry("  - [A](b/c.md)").expect("page");
        assert!(page.nested && page.path.as_deref() == Some("b/c"));
        assert_eq!(entry("- [Later]()").expect("planned").path, None);
        assert!(entry("").is_none());
    }
}
