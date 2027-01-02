# Website: publish from Git

- PR: #198
- Summary: with `apps/site/wrangler.jsonc` and `apps/site/build-for-publishing.sh`, Cloudflare can build and publish the website on every merge into `main` (ADR-0029, second amendment). The settings are in `apps/site/README.md`. One sentence on the Japanese home page reads more naturally, as the founder chose.
- Evidence: the script ran in a fresh `ubuntu:24.04` container with 2 CPUs, 8 GB and no Rust, which is what Cloudflare documents for its free plan: 76 seconds, 102 files. `wrangler deploy --dry-run` accepted them, and `wrangler dev` served them with the security headers, addresses without `.html` and status 404 for an unknown page. An independent review led to the notes on the project's name, the token's reach and the GitHub App's access. Not tested: the build at Cloudflare itself.
- Waits on the founder: the merge, then connecting the repository at Cloudflare.
