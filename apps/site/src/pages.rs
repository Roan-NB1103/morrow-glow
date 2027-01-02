//! The pages, each as a view. The export writes the same ones.

use laravel::http::StatusCode;
use laravel::prelude::*;
use laravel::view::{Html, View};

use crate::book::{self, Entry, LANGUAGES, Language, Page};

/// The public address of the site, for the links that must be absolute
/// (search engines). Given at export only, never kept in the repository.
pub fn site() -> Option<String> {
    std::env::var("SITE_URL")
        .ok()
        .map(|url| url.trim_end_matches('/').to_owned())
        .filter(|url| !url.is_empty())
}

/// The stream that Google Analytics counts visits in ("G-…"). Given at export
/// only, like the address; without it the site has no analytics.
pub fn analytics() -> Option<String> {
    std::env::var("GA_MEASUREMENT_ID")
        .ok()
        .filter(|id| !id.is_empty())
}

/// The pages written by hand, beside the home page.
pub const PLAIN: [&str; 2] = ["profile", "privacy"];

const LOGO: &str = include_str!("../../../brand/logo.svg");

/// The name as a picture, inside the page so that it takes the text's color.
fn logo() -> Html {
    Html::raw(LOGO)
}

/// The same on the home page's picture. Gradients of its own: those of the
/// header have the header's text color, which is dark in the light theme.
fn big_logo() -> Html {
    Html::raw(LOGO.replace("logo-", "big-logo-"))
}

pub async fn root() -> View {
    root_view()
}

pub async fn home(Params(language): Params<Language>) -> View {
    home_view(language)
}

pub async fn profile(Params(language): Params<Language>) -> View {
    plain_view(language, "profile")
}

pub async fn privacy(Params(language): Params<Language>) -> View {
    plain_view(language, "privacy")
}

pub async fn search(Params(language): Params<Language>) -> Response {
    match sections(language) {
        Ok(sections) => Json(sections).into_response(),
        Err(error) => failed(&error),
    }
}

// The next three only while editing: a published site serves the files.

pub async fn picture(Params(name): Params<String>) -> Response {
    file(&book::pictures(), &name)
}

pub async fn brand(Params(name): Params<String>) -> Response {
    file(&book::brand(), &name)
}

pub async fn font(Params(name): Params<String>) -> Response {
    file(&book::brand().join("fonts"), &name)
}

fn file(directory: &std::path::Path, name: &str) -> Response {
    let Some(bytes) = book::file(directory, name) else {
        return StatusCode::NOT_FOUND.into_response();
    };
    // Browsers take a style sheet or an SVG only with its type.
    let kind = match name.rsplit('.').next() {
        Some("css") => "text/css",
        Some("svg") => "image/svg+xml",
        Some("png") => "image/png",
        Some("woff2") => "font/woff2",
        _ => "application/octet-stream",
    };
    ([("content-type", kind)], bytes).into_response()
}

pub async fn page(Params((language, path)): Params<(Language, String)>) -> Response {
    match doc_view(language, &path) {
        Ok(Some(view)) => view.into_response(),
        Ok(None) => StatusCode::NOT_FOUND.into_response(),
        Err(error) => failed(&error),
    }
}

/// Only the people who edit the pages see this.
fn failed(error: &str) -> Response {
    (StatusCode::INTERNAL_SERVER_ERROR, error.to_owned()).into_response()
}

pub fn root_view() -> View {
    view("root", data! { site => site(), analytics => analytics() })
}

pub fn home_view(language: Language) -> View {
    by_hand(language, "home", "")
}

pub fn plain_view(language: Language, name: &str) -> View {
    by_hand(language, name, &format!("/{name}"))
}

fn by_hand(language: Language, name: &str, path: &str) -> View {
    let (here, there) = (language.code(), language.other().code());
    view(
        format!("{name}-{here}"),
        data! {
            language => here,
            path => format!("/{here}{path}"),
            ja => format!("/ja{path}"),
            en => format!("/en{path}"),
            other => format!("/{there}{path}"),
            site => site(),
            analytics => analytics(),
            diagrams => name == "home",
        },
    )
    .with_html("logo", logo())
    .with_html("big_logo", big_logo())
}

pub fn doc_view(language: Language, path: &str) -> Result<Option<View>, String> {
    let Some(page) = book::page(language, path)? else {
        return Ok(None);
    };
    let entries = book::summary(language)?;
    let pages: Vec<&Entry> = entries.iter().filter(|e| e.path.is_some()).collect();
    let at = pages
        .iter()
        .position(|e| e.path.as_deref() == Some(path))
        .unwrap_or(0);
    let other = language.other();
    let translated = book::summary(other)?
        .iter()
        .any(|e| e.path.as_deref() == Some(path));
    let elsewhere = if translated {
        book::address(other, path)
    } else {
        format!("/{}", other.code())
    };
    let (ja, en) = match language {
        Language::Ja => (book::address(language, path), elsewhere.clone()),
        Language::En => (elsewhere.clone(), book::address(language, path)),
    };
    let Page {
        title,
        description,
        html,
        headings,
        diagrams,
        source,
        ..
    } = page;
    let current = path.to_owned();
    let previous = at.checked_sub(1).map(|i| pages[i].clone());
    let next = pages.get(at + 1).map(|e| (*e).clone());
    Ok(Some(
        view(
            "doc",
            data! {
                title, description, headings, diagrams, source, entries, current, previous, next, ja, en,
                language => language.code(),
                path => book::address(language, path),
                other => elsewhere,
                site => site(),
                analytics => analytics(),
            },
        )
        .with_html("logo", logo())
        .with_html("body", Html::raw(html)),
    ))
}

pub fn sections(language: Language) -> Result<Vec<book::Section>, String> {
    let mut all = Vec::new();
    for path in paths(language)? {
        if let Some(page) = book::page(language, &path)? {
            all.extend(page.sections);
        }
    }
    Ok(all)
}

/// The pages of a language, in order.
pub fn paths(language: Language) -> Result<Vec<String>, String> {
    Ok(book::summary(language)?
        .into_iter()
        .filter_map(|e| e.path)
        .collect())
}

/// Every address of the site, for the site map.
pub fn addresses() -> Result<Vec<String>, String> {
    let mut all = Vec::new();
    for language in LANGUAGES {
        all.push(format!("/{}", language.code()));
        all.extend(PLAIN.map(|name| format!("/{}/{name}", language.code())));
        all.extend(
            paths(language)?
                .iter()
                .map(|path| book::address(language, path)),
        );
    }
    Ok(all)
}
