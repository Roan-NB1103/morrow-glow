//! `site:export DIRECTORY`: the whole site as static files. A page `/ja/docs/a`
//! becomes `ja/docs/a.html`, which static hosts serve without the ending.

use std::fs;
use std::path::{Path, PathBuf};

use laravel::console::{Console, clap};
use laravel::view::View;

use crate::book::{self, LANGUAGES};
use crate::pages;

/// Write the site as static files.
#[derive(clap::Parser)]
#[command(name = "site:export")]
pub struct Export {
    /// A directory that does not exist yet or is empty.
    directory: PathBuf,
}

#[laravel::console::command]
impl Export {
    async fn handle(self, console: &mut Console) -> laravel::Result<()> {
        // Here and not in `export`: the tests run without the download.
        if !Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("public/mermaid.min.js")
            .is_file()
        {
            return Err(std::io::Error::other(
                "public/mermaid.min.js is missing, so no diagram would show: run ./fetch-mermaid.sh",
            )
            .into());
        }
        let count = export(&self.directory).map_err(std::io::Error::other)?;
        console.success(format!("{count} pages in {}", self.directory.display()));
        Ok(())
    }
}

/// Returns the number of pages.
pub fn export(to: &Path) -> Result<usize, String> {
    if fs::read_dir(to).is_ok_and(|mut files| files.next().is_some()) {
        return Err(format!("{} is not empty", to.display()));
    }
    copy(&Path::new(env!("CARGO_MANIFEST_DIR")).join("public"), to)?;
    let mut count = 0;
    let mut page = |name: String, view: View| {
        count += 1;
        let html = view.render().map_err(|e| format!("{name}: {e}"))?;
        write(&to.join(name), html.into_string().as_bytes())
    };
    page("index.html".to_owned(), pages::root_view())?;
    for language in LANGUAGES {
        let code = language.code();
        page(format!("{code}.html"), pages::home_view(language))?;
        for path in pages::paths(language)? {
            let view = pages::doc_view(language, &path)?
                .ok_or_else(|| format!("{path} is not in the table of contents"))?;
            page(format!("{code}/docs/{path}.html"), view)?;
        }
        let sections =
            serde_json::to_vec(&pages::sections(language)?).map_err(|e| e.to_string())?;
        write(&to.join(code).join("search.json"), &sections)?;
    }
    copy(&book::pictures(), &to.join("images"))?;
    copy(&book::brand(), &to.join("brand"))?;
    if let Some(site) = pages::site() {
        write(&to.join("sitemap.xml"), sitemap(&site)?.as_bytes())?;
        let robots = format!("User-agent: *\nAllow: /\nSitemap: {site}/sitemap.xml\n");
        write(&to.join("robots.txt"), robots.as_bytes())?;
    }
    Ok(count)
}

fn sitemap(site: &str) -> Result<String, String> {
    let urls: String = pages::addresses()?
        .iter()
        .map(|address| format!("<url><loc>{site}{address}</loc></url>\n"))
        .collect();
    Ok(format!(
        "<?xml version=\"1.0\"?>\n\
         <urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n{urls}</urlset>\n"
    ))
}

fn write(file: &Path, bytes: &[u8]) -> Result<(), String> {
    file.parent()
        .map_or(Ok(()), fs::create_dir_all)
        .and_then(|()| fs::write(file, bytes))
        .map_err(|e| format!("{}: {e}", file.display()))
}

fn copy(from: &Path, to: &Path) -> Result<(), String> {
    let failed = |e: std::io::Error| format!("{}: {e}", from.display());
    for file in fs::read_dir(from).map_err(failed)? {
        let file = file.map_err(failed)?;
        let to = to.join(file.file_name());
        if file.path().is_dir() {
            copy(&file.path(), &to)?;
        } else {
            write(&to, &fs::read(file.path()).map_err(failed)?)?;
        }
    }
    Ok(())
}
