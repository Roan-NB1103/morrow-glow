//! Reading artifact files: inside one directory, bounded in size, strict UTF-8
//! and strict JSON.

use crate::error::{ErrorCode, ExtractError};
use crate::sha256;
use serde::Deserialize;
use serde::de::{self, DeserializeOwned, Deserializer, MapAccess, Visitor};
use std::collections::BTreeMap;
use std::fmt;
use std::fs::File;
use std::io::{ErrorKind, Read};
use std::marker::PhantomData;
use std::path::{Component, Path, PathBuf};

/// The largest artifact file read: 64 MiB (ADR-0014).
pub const MAX_ARTIFACT_BYTES: u64 = 64 * 1024 * 1024;

/// A directory of artifacts. Files are read only if they resolve to a path
/// inside it, so a symbolic link cannot lead the extractor elsewhere.
///
/// Limitation: a writer that swaps a directory for a link, or a file for a
/// named pipe, while a file is being opened is not detected; extractors read a
/// run's directory after the run, from a read-only mount (ADR-0014 point 6).
#[derive(Debug)]
pub struct ArtifactDir {
    root: PathBuf,
}

/// One artifact file as read: its name inside the directory, its text and the
/// SHA-256 of its bytes.
#[derive(Debug)]
pub struct Artifact {
    pub name: String,
    pub text: String,
    pub sha256: String,
}

impl ArtifactDir {
    pub fn open(path: &Path) -> Result<Self, ExtractError> {
        let root = path.canonicalize().map_err(|e| {
            let code = if e.kind() == ErrorKind::NotFound {
                ErrorCode::NotFound
            } else {
                ErrorCode::Io
            };
            ExtractError::new(code, None, format!("artifacts directory: {e}"))
        })?;
        if !root.is_dir() {
            return Err(ExtractError::new(
                ErrorCode::NotAFile,
                None,
                "the artifacts path is not a directory",
            ));
        }
        Ok(Self { root })
    }

    /// Reads `name`, a plain file name or a relative path without `..`.
    /// `Ok(None)` if it does not exist.
    pub fn read_optional(&self, name: &str, limit: u64) -> Result<Option<Artifact>, ExtractError> {
        let err = |code, message: String| ExtractError::new(code, Some(name), message);
        let relative = Path::new(name);
        if name.is_empty()
            || !relative
                .components()
                .all(|c| matches!(c, Component::Normal(_)))
        {
            return Err(err(
                ErrorCode::OutsideDirectory,
                "not a relative path inside the artifacts directory".into(),
            ));
        }
        let path = self.root.join(relative);
        let resolved = match path.canonicalize() {
            Ok(p) => p,
            Err(e) if e.kind() == ErrorKind::NotFound => {
                // A dangling link is refused, not taken as a missing file.
                return match path.symlink_metadata() {
                    Ok(_) => Err(err(
                        ErrorCode::OutsideDirectory,
                        "a symbolic link that leads nowhere".into(),
                    )),
                    Err(_) => Ok(None),
                };
            }
            Err(e) => return Err(err(ErrorCode::Io, e.to_string())),
        };
        if !resolved.starts_with(&self.root) {
            return Err(err(
                ErrorCode::OutsideDirectory,
                "resolves to a path outside the artifacts directory".into(),
            ));
        }
        // Check the kind before opening: opening a named pipe (FIFO) for
        // reading would wait for a writer.
        let kind = std::fs::metadata(&resolved).map_err(|e| err(ErrorCode::Io, e.to_string()))?;
        if !kind.is_file() {
            return Err(err(ErrorCode::NotAFile, "not a regular file".into()));
        }
        let file = File::open(&resolved).map_err(|e| err(ErrorCode::Io, e.to_string()))?;
        let meta = file
            .metadata()
            .map_err(|e| err(ErrorCode::Io, e.to_string()))?;
        if !meta.is_file() {
            return Err(err(ErrorCode::NotAFile, "not a regular file".into()));
        }
        if meta.len() > limit {
            return Err(err(
                ErrorCode::TooLarge,
                format!("{} bytes, more than the limit of {limit}", meta.len()),
            ));
        }
        // The file may grow after the size check: read at most one byte more.
        let mut bytes = Vec::with_capacity(usize::try_from(meta.len()).unwrap_or(0));
        file.take(limit + 1)
            .read_to_end(&mut bytes)
            .map_err(|e| err(ErrorCode::Io, e.to_string()))?;
        if bytes.len() as u64 > limit {
            return Err(err(
                ErrorCode::TooLarge,
                format!("more than the limit of {limit} bytes"),
            ));
        }
        let sha256 = sha256::hex_digest(&bytes);
        let text = String::from_utf8(bytes).map_err(|e| {
            err(
                ErrorCode::NotUtf8,
                format!("invalid UTF-8 at byte {}", e.utf8_error().valid_up_to()),
            )
        })?;
        Ok(Some(Artifact {
            name: name.to_owned(),
            text,
            sha256,
        }))
    }

    /// Reads `name`; a missing file is an error.
    pub fn read(&self, name: &str, limit: u64) -> Result<Artifact, ExtractError> {
        self.read_optional(name, limit)?
            .ok_or_else(|| ExtractError::new(ErrorCode::NotFound, Some(name), "file not found"))
    }
}

impl Artifact {
    /// Parses the text as strict JSON (RFC 8259: no comments, no trailing
    /// commas) into `T`. Fields that `T` does not name are ignored; maps read
    /// through [`UniqueMap`] and struct fields refuse repeated keys.
    pub fn parse_json<T: DeserializeOwned>(&self) -> Result<T, ExtractError> {
        serde_json::from_str(&self.text).map_err(|e| {
            let text = e.to_string();
            let code = if text.starts_with("duplicate ") {
                ErrorCode::DuplicateKey
            } else {
                ErrorCode::InvalidJson
            };
            ExtractError::new(code, Some(&self.name), text)
        })
    }
}

/// A JSON object read into a sorted map that refuses a key seen twice.
/// (`serde_json` keeps the last value of a repeated key without a word.)
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UniqueMap<V>(pub BTreeMap<String, V>);

impl<V> Default for UniqueMap<V> {
    fn default() -> Self {
        Self(BTreeMap::new())
    }
}

impl<'de, V: Deserialize<'de>> Deserialize<'de> for UniqueMap<V> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct MapVisitor<V>(PhantomData<V>);
        impl<'de, V: Deserialize<'de>> Visitor<'de> for MapVisitor<V> {
            type Value = UniqueMap<V>;
            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("a JSON object")
            }
            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
                let mut out = BTreeMap::new();
                while let Some(key) = map.next_key::<String>()? {
                    if out.contains_key(&key) {
                        return Err(de::Error::custom(format_args!("duplicate key {key:?}")));
                    }
                    let value = map.next_value()?;
                    out.insert(key, value);
                }
                Ok(UniqueMap(out))
            }
        }
        deserializer.deserialize_map(MapVisitor(PhantomData))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    /// A fresh directory under the target directory, removed by the caller.
    pub(crate) fn scratch(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("mg-connector-sdk-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[derive(Deserialize, Debug)]
    struct Doc {
        a: u32,
        #[serde(default)]
        m: UniqueMap<u32>,
    }

    #[test]
    fn reads_inside_the_directory_and_hashes_the_bytes() {
        let dir = scratch("read");
        fs::write(dir.join("abc.json"), "abc").unwrap();
        fs::create_dir(dir.join("sub")).unwrap();
        fs::write(dir.join("sub/x.json"), "{}").unwrap();
        let ad = ArtifactDir::open(&dir).unwrap();
        let a = ad.read("abc.json", 10).unwrap();
        assert_eq!(a.text, "abc");
        assert_eq!(
            a.sha256,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_eq!(ad.read("sub/x.json", 10).unwrap().text, "{}");
        assert!(ad.read_optional("missing.json", 10).unwrap().is_none());
        assert_eq!(
            ad.read("missing.json", 10).unwrap_err().code,
            ErrorCode::NotFound
        );
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn refuses_paths_and_links_out_of_the_directory() {
        let dir = scratch("links");
        let inner = dir.join("artifacts");
        fs::create_dir(&inner).unwrap();
        fs::write(dir.join("secret.json"), "{}").unwrap();
        fs::write(inner.join("ok.json"), "{}").unwrap();
        std::os::unix::fs::symlink(dir.join("secret.json"), inner.join("out.json")).unwrap();
        std::os::unix::fs::symlink("ok.json", inner.join("in.json")).unwrap();
        std::os::unix::fs::symlink("nowhere.json", inner.join("dangling.json")).unwrap();
        let ad = ArtifactDir::open(&inner).unwrap();
        for name in [
            "out.json",
            "../secret.json",
            "/etc/hostname",
            "",
            ".",
            "dangling.json",
        ] {
            assert_eq!(
                ad.read(name, 10).unwrap_err().code,
                ErrorCode::OutsideDirectory,
                "{name:?}"
            );
        }
        // A link that stays inside the directory is followed.
        assert_eq!(ad.read("in.json", 10).unwrap().text, "{}");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn refuses_large_files_directories_and_invalid_utf8() {
        let dir = scratch("limits");
        fs::write(dir.join("big.json"), "12345678901").unwrap();
        fs::write(dir.join("bad.json"), b"{\"a\":\"\xff\"}").unwrap();
        fs::create_dir(dir.join("d.json")).unwrap();
        let ad = ArtifactDir::open(&dir).unwrap();
        assert_eq!(
            ad.read("big.json", 10).unwrap_err().code,
            ErrorCode::TooLarge
        );
        assert!(ad.read("big.json", 11).is_ok());
        assert_eq!(
            ad.read("bad.json", 100).unwrap_err().code,
            ErrorCode::NotUtf8
        );
        assert_eq!(
            ad.read("d.json", 100).unwrap_err().code,
            ErrorCode::NotAFile
        );
        assert_eq!(
            ArtifactDir::open(&dir.join("big.json")).unwrap_err().code,
            ErrorCode::NotAFile
        );
        // A named pipe is refused without being opened (opening it would
        // wait for a writer); the read runs on a thread so that a regression
        // fails the test instead of hanging it.
        let fifo = dir.join("fifo.json");
        let made = std::process::Command::new("mkfifo").arg(&fifo).status();
        if made.is_ok_and(|s| s.success()) {
            let (send, receive) = std::sync::mpsc::channel();
            let root = dir.clone();
            std::thread::spawn(move || {
                let ad = ArtifactDir::open(&root).unwrap();
                let _ = send.send(ad.read("fifo.json", 100).map(|a| a.text));
            });
            let result = receive
                .recv_timeout(std::time::Duration::from_secs(10))
                .expect("reading a named pipe must not wait");
            assert_eq!(result.unwrap_err().code, ErrorCode::NotAFile);
        } else {
            eprintln!("note: mkfifo unavailable; named-pipe case not tested");
        }
        assert_eq!(
            ArtifactDir::open(&dir.join("none")).unwrap_err().code,
            ErrorCode::NotFound
        );
        fs::remove_dir_all(dir).unwrap();
    }

    fn parse(text: &str) -> Result<Doc, ExtractError> {
        Artifact {
            name: "t.json".into(),
            text: text.into(),
            sha256: String::new(),
        }
        .parse_json()
    }

    #[test]
    fn strict_json_and_no_repeated_keys() {
        let doc = parse(r#"{"a":1,"m":{"y":2,"x":1},"other":[1,{"z":null}]}"#).unwrap();
        assert_eq!(doc.a, 1);
        assert_eq!(
            doc.m.0.into_iter().collect::<Vec<_>>(),
            [("x".to_string(), 1), ("y".to_string(), 2)]
        );
        for (text, code) in [
            (r#"{"a":1,"m":{"x":1,"x":2}}"#, ErrorCode::DuplicateKey),
            (r#"{"a":1,"a":2}"#, ErrorCode::DuplicateKey),
            (r#"{"a":1,}"#, ErrorCode::InvalidJson),
            ("{\"a\":1} // c", ErrorCode::InvalidJson),
            ("\u{feff}{\"a\":1}", ErrorCode::InvalidJson),
            (r#"{"a":NaN}"#, ErrorCode::InvalidJson),
            (r#"{"a":"1"}"#, ErrorCode::InvalidJson),
            (r#"{"m":{}}"#, ErrorCode::InvalidJson),
            ("", ErrorCode::InvalidJson),
        ] {
            let e = parse(text).unwrap_err();
            assert_eq!(e.code, code, "{text}: {e}");
            assert_eq!(e.artifact.as_deref(), Some("t.json"));
        }
    }
}
