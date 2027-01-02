//! The files of the dbt docs site: what is served, and that nothing outside
//! the site is.

mod common;

use common::Scratch;
use morrow_glow_control_plane::dbt_docs::read;
use std::fs;

#[test]
fn serves_the_files_of_the_site_with_their_types() {
    let scratch = Scratch::new("dbt-docs");
    let site = scratch.0.join("dbt-runs/docs");
    assert!(read(Some(&site), "index.html").is_none(), "not generated");
    assert!(read(None, "index.html").is_none(), "not configured");
    fs::create_dir_all(site.join("info_schema/v1")).expect("directories");
    fs::create_dir(site.join("assets")).expect("directory");
    for (file, kind) in [
        ("index.html", "text/html; charset=utf-8"),
        ("config.js", "text/javascript; charset=utf-8"),
        ("assets/index-BWXNPNvO.js", "text/javascript; charset=utf-8"),
        ("assets/index-B_H7tQDU.css", "text/css; charset=utf-8"),
        ("info_schema/v1/views.sql", "text/plain; charset=utf-8"),
        (
            "info_schema/v1/dbt.models.parquet",
            "application/octet-stream",
        ),
    ] {
        fs::write(site.join(file), file).expect("written");
        assert_eq!(read(Some(&site), file), Some((kind, file.into())), "{file}");
    }
}

#[test]
fn serves_nothing_outside_the_site() {
    let scratch = Scratch::new("dbt-docs-outside");
    let site = scratch.0.join("dbt-runs/docs");
    fs::create_dir_all(site.join("assets")).expect("directories");
    fs::write(site.join("index.html"), "x").expect("written");
    fs::write(site.join(".hidden"), "x").expect("written");
    fs::write(scratch.0.join("secret"), "x").expect("written");
    std::os::unix::fs::symlink(scratch.0.join("secret"), site.join("link")).expect("link");
    std::os::unix::fs::symlink(&scratch.0, site.join("up")).expect("link");
    for file in [
        "",
        "/",
        "assets",
        "assets/",
        ".hidden",
        "link",
        "up/secret",
        "../../secret",
        "assets/../index.html",
        "assets//index.html",
        "index.html\0",
        "a/b/c/d",
    ] {
        assert!(read(Some(&site), file).is_none(), "{file:?}");
    }
}
