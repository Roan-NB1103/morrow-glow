#!/bin/sh
# Install what the dbt client mounts read-only (compose.dbt.yaml), for the
# machine's architecture, into TARGET (default data/local/dbt-runtime):
#   site/        dbt-oss 2.0.15 and its Python packages, from runtime/requirements.txt with hashes
#   duckdb/      DuckDB 2.0.1's shared library (dbt's driver), checked against runtime/libduckdb.sha256
#   extensions/  DuckDB's httpfs, avro and iceberg extensions, checked against runtime/duckdb-extensions.sha256
# Usage: scripts/install-runtime.sh [TARGET]
# Needs uv (or pip, wheels only), curl, gzip, tar and sha256sum. Downloads about
# 120 MB from GitHub releases and extensions.duckdb.org; nothing is downloaded
# when dbt runs. MG_DBT_PLATFORM=linux/arm64 installs for arm64 on another host.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
target=${1:-$repo/data/local/dbt-runtime}
case "${MG_DBT_PLATFORM:-linux/$(uname -m)}" in
  linux/x86_64 | linux/amd64) arch=amd64 machine=x86_64 ;;
  linux/aarch64 | linux/arm64) arch=arm64 machine=aarch64 ;;
  *) echo "error: unsupported platform ${MG_DBT_PLATFORM:-$(uname -m)}" >&2; exit 2 ;;
esac
python_version=${MG_DBT_PYTHON_VERSION:-3.13}
if [ -e "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
  echo "error: $target is not empty; remove it first" >&2
  exit 1
fi
mkdir -p "$target/site" "$target/duckdb" "$target/extensions" "$target/.download"

# 1. dbt-oss and its packages: every file checked against requirements.txt.
if command -v uv >/dev/null 2>&1; then
  uv pip install --quiet --target "$target/site" --python-platform "$machine-manylinux_2_28" \
    --python-version "$python_version" --require-hashes --only-binary :all: --no-deps -r "$dir/runtime/requirements.txt"
else
  # pip's --platform matches exact tags only: list every tag that uv's
  # "$machine-manylinux_2_28" target accepts (glibc 2.5 to 2.28 on x86_64, 2.17 to
  # 2.28 on aarch64, and the legacy names), or wheels such as cffi's
  # manylinux_2_17 ones are not found.
  case $machine in
    x86_64) oldest=5 legacy="manylinux2014_x86_64 manylinux2010_x86_64 manylinux1_x86_64" ;; # glibc 2.5 (manylinux1, PEP 513)
    *) oldest=17 legacy="manylinux2014_$machine" ;; # glibc 2.17 (manylinux2014, PEP 599)
  esac
  set --
  for p in $legacy; do set -- "$@" --platform "$p"; done
  v=28 # glibc 2.28, the newest that the manylinux_2_28 target accepts
  while [ "$v" -ge "$oldest" ]; do
    set -- "$@" --platform "manylinux_2_${v}_$machine"
    v=$((v - 1))
  done
  python3 -m pip install --quiet --target "$target/site" "$@" \
    --python-version "$python_version" --implementation cp --only-binary=:all: --require-hashes --no-deps \
    -r "$dir/runtime/requirements.txt"
fi

# 2. DuckDB's own shared library, from its GitHub release.
tarball="duckdb-shared-libs-linux-$arch.tar.gz"
curl -fsSL --proto '=https' -o "$target/.download/$tarball" \
  "https://github.com/duckdb/duckdb/releases/download/v2.0.1/$tarball"
if ! (cd "$target/.download" && grep " $tarball\$" "$dir/runtime/libduckdb.sha256" | sha256sum --quiet -c); then
  echo "error: $tarball does not match runtime/libduckdb.sha256" >&2
  exit 1
fi
tar -xzf "$target/.download/$tarball" -C "$target/duckdb" libduckdb.so

# 3. The extensions, at the path DuckDB's INSTALL looks for them.
ext="$target/extensions/v2.0.1/linux_$arch"
mkdir -p "$ext"
for name in iceberg httpfs avro; do
  curl -fsS --proto '=https' "https://extensions.duckdb.org/v2.0.1/linux_$arch/$name.duckdb_extension.gz" |
    gzip -dc >"$ext/$name.duckdb_extension"
done
if ! (cd "$target/extensions" && grep "linux_$arch/" "$dir/runtime/duckdb-extensions.sha256" | sha256sum --quiet -c); then
  echo "error: the DuckDB extensions do not match runtime/duckdb-extensions.sha256" >&2
  exit 1
fi

rm -rf "$target/.download"
chmod -R a+rX "$target"
echo "ok: dbt runtime for linux/$arch installed in $target ($(du -sh "$target" | cut -f1))"
