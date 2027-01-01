//! `scripts/images.sh` with a `docker` that only writes down its arguments:
//! what is built, and what is left because nothing changed.

use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;

/// Answers `image inspect` with the checksum of the last build of that image.
const DOCKER: &str = r#"#!/bin/sh
if [ "$1" = image ]; then
  for image; do :; done
  cat "$FAKE/$image" 2>/dev/null
  exit
fi
echo "$*" >>"$FAKE/calls"
while [ "$#" -gt 1 ]; do
  case $1 in
    --tag) tag=$2 ;;
    --label) echo "${2#*=}" >"$FAKE/$tag" ;;
  esac
  shift
done
[ -e "$FAKE/$tag" ] || : >"$FAKE/$tag"
"#;

fn fake(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("mg-images-{name}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).expect("directory");
    let docker = dir.join("docker");
    std::fs::write(&docker, DOCKER).expect("docker");
    std::fs::set_permissions(&docker, std::fs::Permissions::from_mode(0o755)).expect("mode"); // rwxr-xr-x
    dir
}

/// The images that this run builds, each with whether it ignores the cache.
fn built(dir: &Path, args: &[&str]) -> Vec<(String, bool)> {
    let calls = dir.join("calls");
    let _ = std::fs::remove_file(&calls);
    let path = format!("{}:{}", dir.display(), std::env::var("PATH").expect("PATH"));
    let script = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../deployments/compose/scripts/images.sh"
    );
    let out = Command::new("sh")
        .arg(script)
        .args(args)
        .env("PATH", path)
        .env("FAKE", dir)
        .output()
        .expect("images.sh");
    assert!(out.status.success(), "{out:?}");
    std::fs::read_to_string(&calls)
        .unwrap_or_default()
        .lines()
        .map(|call| {
            let mut words = call.split(' ').skip_while(|w| *w != "--tag");
            let tag = words.nth(1).expect("a tag").to_owned();
            (tag, call.contains("--no-cache"))
        })
        .collect()
}

#[test]
fn only_what_changed_is_built_and_rebuild_builds_every_image() {
    let dir = fake("all");
    let all = |no_cache: [bool; 3]| {
        ["morrow-glow-dagster", "morrow-glow-pipeline", "morrow-glow"]
            .iter()
            .zip(no_cache)
            .map(|(name, fresh)| (format!("{name}:local"), fresh))
            .collect::<Vec<_>>()
    };
    assert_eq!(built(&dir, &["pipeline", "app"]), all([false; 3])); // the 3 images
    assert_eq!(built(&dir, &["pipeline", "app"]), []);
    // The second pipeline image shares the layers that the first just made.
    let rebuilt = built(&dir, &["--rebuild", "pipeline", "app"]);
    assert_eq!(rebuilt, all([true, false, true]));
    std::fs::remove_dir_all(&dir).expect("removed");
}
