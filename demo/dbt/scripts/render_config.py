"""Write dbt's profiles.yml and catalogs.yml from this project's templates.

    python3 -I render_config.py PRINCIPAL CATALOG_SECRET PROFILES_OUT CATALOGS_OUT

Run by the containers' entry points (entry.sh here and in demo/dagster/scripts).
profiles.yml.in gets the catalog PRINCIPAL with its secret, the S3 keys, and the
ports and region; catalogs.yml gets ports and region only, never a secret. The
secrets come from the Compose secret files, so no value passes through an
environment variable or an argument list (ADR-0006). The ports and the region
come from config/defaults.env (ADR-0022). Files are created with mode 0600; an
existing one is an error.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SECRETS = Path("/run/secrets")
SHARED = ("MG_POLARIS_CATALOG_CONTAINER_PORT", "MG_RUSTFS_S3_CONTAINER_PORT", "MG_RUSTFS_REGION")


def secret(name: str) -> str:
    value = (SECRETS / name).read_text(encoding="utf-8").rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9]+", value):
        sys.exit(f"error: secret {name} is not alphanumeric")
    return value


def shared_defaults() -> dict[str, str]:
    """The SHARED values, from the nearest config/defaults.env above this file:
    the repository, or /opt/morrow-glow in the pipeline image."""
    for parent in Path(__file__).resolve().parents:
        path = parent / "config" / "defaults.env"
        if path.is_file():
            pairs = (line.partition("=") for line in path.read_text(encoding="utf-8").splitlines())
            found = {name: value for name, _, value in pairs if name in SHARED}
            missing = [name for name in SHARED if not found.get(name)]
            if missing:
                sys.exit(f"error: {path}: no {', '.join(missing)}")
            return found
    sys.exit(f"error: no config/defaults.env above {__file__}")


def render(template: Path, values: dict[str, str]) -> str:
    text = template.read_text(encoding="utf-8")
    for name, value in values.items():
        text = text.replace(f"@{name}@", value)
    if "@MG_" in text:
        sys.exit(f"error: {template.name} has an unknown placeholder")
    return text


def write(path: str, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def main(principal: str, catalog_secret: str, profiles_out: str, catalogs_out: str) -> None:
    shared = shared_defaults()
    secrets = {
        "MG_POLARIS_CLIENT_ID": principal,
        "MG_POLARIS_CLIENT_SECRET": secret(catalog_secret),
        "MG_RUSTFS_ACCESS_KEY": secret("rustfs_access_key"),
        "MG_RUSTFS_SECRET_KEY": secret("rustfs_secret_key"),
    }
    write(profiles_out, render(PROJECT / "profiles.yml.in", shared | secrets))
    write(catalogs_out, render(PROJECT / "catalogs.yml", shared))


if __name__ == "__main__":
    main(*sys.argv[1:])
