//! The exported site: every page in both languages, every link and picture
//! resolved, and the addresses for search engines only when one is given.

use std::collections::HashSet;
use std::path::{Path, PathBuf};

use laravel::testing::prelude::*;

fn files(dir: &Path, all: &mut Vec<PathBuf>) {
    for file in std::fs::read_dir(dir).expect("directory") {
        let path = file.expect("file").path();
        if path.is_dir() {
            files(&path, all);
        } else {
            all.push(path);
        }
    }
}

/// The values of `name="…"` in a page.
fn values<'a>(html: &'a str, name: &str) -> Vec<&'a str> {
    html.split(&format!(" {name}=\""))
        .skip(1)
        .filter_map(|rest| rest.split('"').next())
        .collect()
}

/// Undoes the percent-encoding of the Japanese headings in links.
fn decode(text: &str) -> String {
    let mut bytes = Vec::new();
    let mut rest = text.as_bytes();
    while let Some((first, after)) = rest.split_first() {
        let hex = (*first == b'%')
            .then(|| after.get(..2))
            .flatten()
            .and_then(|h| std::str::from_utf8(h).ok())
            .and_then(|h| u8::from_str_radix(h, 16).ok());
        bytes.push(hex.unwrap_or(*first));
        rest = if hex.is_some() { &after[2..] } else { after };
    }
    String::from_utf8(bytes).expect("UTF-8")
}

#[laravel::test]
async fn every_page_is_exported_and_every_link_leads_somewhere(_app: Application) {
    let to = std::env::temp_dir().join(format!("mg-site-{}", std::process::id()));
    let count = app::export::export(&to).expect("exported");
    assert!(app::export::export(&to).is_err(), "writes over nothing");
    let mut all = Vec::new();
    files(&to, &mut all);
    let known: HashSet<String> = all
        .iter()
        .map(|f| format!("/{}", f.strip_prefix(&to).expect("inside").display()))
        .collect();
    let mut pages = 0;
    for file in all
        .iter()
        .filter(|f| f.extension().is_some_and(|e| e == "html"))
    {
        let html = std::fs::read_to_string(file).expect("page");
        pages += 1;
        let links = values(&html, "href")
            .into_iter()
            .chain(values(&html, "src"));
        for link in links.filter(|l| !l.starts_with("http")) {
            let (path, anchor) = link.split_once('#').unwrap_or((link, ""));
            let target = if path.is_empty() {
                file.clone()
            } else if known.contains(path) || path == "/mermaid.min.js" {
                // fetch-mermaid.sh puts it there, outside the repository.
                continue;
            } else {
                assert!(
                    known.contains(&format!("{path}.html")),
                    "{}: {link}",
                    file.display()
                );
                to.join(format!("{}.html", path.trim_start_matches('/')))
            };
            if !anchor.is_empty() {
                let there = std::fs::read_to_string(target).expect("target");
                assert!(
                    values(&there, "id").contains(&decode(anchor).as_str()),
                    "{}: {link}",
                    file.display()
                );
            }
        }
        assert!(!html.contains("rel=\"canonical\""), "no address was given");
        assert!(!html.contains("analytics.js"), "no analytics was asked for");
    }
    assert_eq!(pages, count + 1, "and the page for a wrong address");
    std::fs::remove_dir_all(&to).expect("removed");
}

#[test]
fn both_languages_have_the_same_pages() {
    use app::book::Language::{En, Ja};
    assert_eq!(app::pages::paths(Ja), app::pages::paths(En));
}

#[laravel::test]
async fn the_pages_are_served_while_editing(app: Application) {
    app.get("/ja").await.assert_ok();
    app.get("/en/docs/introduction").await.assert_ok();
    app.get("/ja/profile").await.assert_ok();
    app.get("/en/privacy").await.assert_ok();
    app.get("/images/lineage.png").await.assert_ok();
    app.get("/brand/brand.css").await.assert_ok();
    app.get("/en/search.json").await.assert_ok();
    for wrong in [
        "/fr",
        "/ja/docs/none",
        "/images/none.png",
        "/brand/none.css",
    ] {
        app.get(wrong).await.assert_not_found();
    }
}
