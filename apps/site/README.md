# Website

The public website: a home page and the [handbook](../../docs/handbook/README.md), in Japanese (`/ja`) and English (`/en`). It is a laravel-rust application, like the web UI, that renders Markdown on the server. `site:export` writes every page to a file, so any static host can serve it without a server.

| Address | Page |
|---|---|
| `/` | Goes to the language of the browser |
| `/ja`, `/en` | Home |
| `/ja/profile`, `/en/profile` | The developer and how to get in touch |
| `/ja/privacy`, `/en/privacy` | What is sent, and the button that turns analytics off |
| `/ja/docs/…`, `/en/docs/…` | The handbook |
| `/ja/search.json`, `/en/search.json` | What the search in the browser reads |

## For developers

Run in `apps/site`. `fetch-mermaid.sh` downloads the library that draws the diagrams (checked against its checksum) and is needed once.

```sh
./fetch-mermaid.sh
export APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
cargo run                                   # edit and reload
cargo run -- site:export /path/to/new-dir   # the files to publish
cargo test                                  # every page and every link
```

`SITE_URL=https://…` in the environment of `site:export` adds what search engines need: canonical addresses, the other language of each page, `sitemap.xml` and `robots.txt`. The address is not written in this repository.

`GA_MEASUREMENT_ID=G-…` in the same place adds Google Analytics 4, without advertising features, and allows Google's hosts in the security headers (ADR-0029, amendment). Without it the site has no analytics. The ID is not written in this repository either.

`public/hero.jpg` is the picture at the top (2:1, the sun on the right, quiet on the left, where the text stands). The addresses of the icons for GitHub, X and LinkedIn are in `resources/views/links.html`; an empty one shows no icon.

Colors, fonts and the sign come from [`brand/`](../../brand/brand.css), which the export copies ([design system](../../docs/design-system.md)).

### Publish from Git

Cloudflare can build and publish the site on every merge into `main` (Workers Builds, [ADR-0029](../../docs/adr/0029-website.md), amendment). [`wrangler.jsonc`](wrangler.jsonc) says what is uploaded, [`build-for-publishing.sh`](build-for-publishing.sh) makes it: Cloudflare's machine has no Rust, so the script installs it first. Before connecting, the project at Cloudflare must have the `name` in `wrangler.jsonc`; otherwise Cloudflare opens a public pull request that changes it. Give its GitHub App this repository only ("Only select repositories"), then connect it in the project's settings under "Builds":

| Setting | Value |
|---|---|
| Git branch | `main`; "Enable Preview Builds" off from the start |
| Root directory | `apps/site` |
| Build command | `./build-for-publishing.sh` |
| Deploy command | `npx wrangler@4.177.0 deploy` |
| Build watch paths | `apps/site/*`, `brand/*`, `docs/handbook/*`, `rust-toolchain.toml` |
| Build variables | `SITE_URL`, and `GA_MEASUREMENT_ID` for analytics |

The domain stays as set at Cloudflare. To go back to an earlier version, choose it under "Deployments"; the next merge publishes `main` again.

`public/_headers` sets the security headers on hosts that read it, such as Cloudflare. Without analytics, scripts come from the site itself only and the site sets no cookies; the browser keeps the chosen theme.
