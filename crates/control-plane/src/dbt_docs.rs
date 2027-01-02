//! The files of the dbt docs site, which the code location writes
//! (demo/dagster/scripts/dbt_docs.py; ADR-0031). Read as they are, one per
//! request; the web UI adds the headers that keep the page to itself.

use std::path::Path;

/// The largest file read: the site's largest is about 3 MB (project choice).
const FILE_MAX_BYTES: u64 = 32 * 1024 * 1024;
/// The deepest path of the site: info_schema/v1/FILE.
const PATH_MAX_PARTS: usize = 3;

/// The longest path accepted (the OpenAPI document states it).
pub const FILE_MAX_CHARS: usize = 128;

/// A file name of the site; no name of a hidden file, `.` or `..`.
fn name(part: &str) -> bool {
    !part.starts_with('.')
        && !part.is_empty()
        && part
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

fn media_type(file: &str) -> &'static str {
    match file.rsplit_once('.').map(|(_, extension)| extension) {
        Some("html") => "text/html; charset=utf-8",
        Some("js") => "text/javascript; charset=utf-8",
        Some("css") => "text/css; charset=utf-8",
        Some("sql") => "text/plain; charset=utf-8",
        Some("svg") => "image/svg+xml",
        Some("woff2") => "font/woff2",
        _ => "application/octet-stream",
    }
}

/// `index.html`, `assets/NAME` or the like: the only form of a path that is
/// looked up.
pub fn valid_file(file: &str) -> bool {
    file.len() <= FILE_MAX_CHARS
        && file.split('/').count() <= PATH_MAX_PARTS
        && file.split('/').all(name)
}

/// The media type and the content of `file` in `site`; none when there is no
/// such file, for example before the first generation.
pub fn read(site: Option<&Path>, file: &str) -> Option<(&'static str, Vec<u8>)> {
    if !valid_file(file) {
        return None;
    }
    // No symbolic link on the way: what is read is in the site.
    let mut path = site?.to_path_buf();
    for part in file.split('/') {
        path.push(part);
        if std::fs::symlink_metadata(&path).ok()?.is_symlink() {
            return None;
        }
    }
    let found = std::fs::metadata(&path).ok()?;
    if !found.is_file() || found.len() > FILE_MAX_BYTES {
        return None;
    }
    Some((media_type(file), std::fs::read(&path).ok()?))
}
