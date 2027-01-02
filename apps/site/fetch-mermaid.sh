#!/bin/sh
# Puts the pinned Mermaid (MIT) into public/, which draws the diagrams in the
# visitor's browser. Not in the repository: it is 3 MB of generated code.
set -eu
cd "$(dirname "$0")"
version=13.0.0
# The registry's own integrity value of this version, checked 2027-01-01.
sum=0Uk8PJOpT+swi1Pl+tuja0rpeBFNpC8KXNQwFqyBvggxR3ywmM6fA4JJDSJCTjFvPHSjlly7dsuedjHZR4GGIQ==
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL -o "$work/mermaid.tgz" "https://registry.npmjs.org/mermaid/-/mermaid-$version.tgz"
got=$(openssl dgst -sha512 -binary "$work/mermaid.tgz" | base64 | tr -d '\n')
[ "$got" = "$sum" ] || { echo "mermaid $version has another checksum: $got" >&2; exit 1; }
tar -xzf "$work/mermaid.tgz" -C "$work" package/dist/mermaid.min.js package/LICENSE
{ echo '/*!'; cat "$work/package/LICENSE"; echo '*/'; cat "$work/package/dist/mermaid.min.js"; } > public/mermaid.min.js
