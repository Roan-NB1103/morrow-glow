# Website

The public website: a home page and the [handbook](../../docs/handbook/README.md), in Japanese (`/ja`) and English (`/en`). It is a laravel-rust application, like the web UI, that renders Markdown on the server. `site:export` writes every page to a file, so any static host can serve it without a server.

| Address | Page |
|---|---|
| `/` | Goes to the language of the browser |
| `/ja`, `/en` | Home |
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

Colors, fonts and the sign come from [`brand/`](../../brand/brand.css), which the export copies ([design system](../../docs/design-system.md)).

`public/_headers` sets the security headers on hosts that read it, such as Cloudflare Pages. Scripts come from the site itself only, and the site sets no cookies and has no analytics; the browser keeps the chosen theme.
