# ADR-0029: The website is a laravel-rust application, published as static files

- Status: Proposed (2027-01-01). Decisions 1 to 3 record what the founder asked for in the agent session on 2027-01-01; 4 to 7 are the agent's proposal and are accepted with the merge.
- Date: 2027-01-01
- Deciders: founder
- Amended: 2027-01-02, decisions 3 and 7 and the consequence on publishing (see the two amendments of 2027-01-02)
- Related: ADR-0017 (laravel-rust in the web UI), ADR-0027 (learning playground)

## Context

The handbook needs a place where people can read it without a checkout. The founder wants the project site and, later, a technical blog beside it, with links both ways, built with laravel-rust, in Japanese and English, and hosted on Cloudflare for as little money as possible.

## Decision

1. **`apps/site` is a laravel-rust application**, a workspace of its own like `apps/web`. Its layout follows common documentation sites: contents on the left, the page in the middle, its headings on the right, a search.
2. **Japanese and English, both complete.** The same pages exist in both, checked by a test.
3. **The home and profile pages are made by hand** later; for now there is a plain home page.
4. **The language is part of the address**: `/ja/…` and `/en/…`. A reader can share a page in their language, search engines list both, and every page stays a plain file. A switch inside the page would need JavaScript or a server to show the right text. `/` leads to the browser's language.
5. **Published as static files.** `site:export` renders every page to a file. Nothing runs on a server, so there is nothing to patch or pay for; static files fit Cloudflare's free plan (to be confirmed on the founder's account).
6. **One source**: the Markdown in `docs/handbook`, also readable on GitHub. mdBook, approved for this on the same day, is not used after all: it would be a second renderer of the same pages.
7. **Nothing from other hosts.** The scripts come from the site; no cookies, analytics or fonts from elsewhere. Diagrams are drawn in the browser by a pinned Mermaid.

## Amendment 2027-01-02

The founder asked for Google Analytics 4, a picture at the top, the name as an SVG, and links to the developer's profiles at the top, in the footer and on a profile page.

- **Analytics, only when asked for at export.** `GA_MEASUREMENT_ID` adds the script and opens the security policy for the hosts that Google lists, and nothing else. Without it the site stays as decision 7 says. The ID belongs to a deployment and is not in the repository, so a copy of the site never counts into the founder's account.
- **As little as the purpose needs:** no advertising features; no analytics cookies for visits from the EEA, the United Kingdom and Switzerland, where they need consent first, only counts without an identifier; so no consent banner (the agent's judgement, not legal advice); a privacy page that says what is sent, with a button that turns analytics off and deletes its cookies.
- Everything else still comes from the site itself: the picture, the name (`brand/logo.svg`) and the icons (Bootstrap Icons, MIT, in the page).
- Alternatives: Cloudflare Web Analytics, which needs no cookies and less code, but shows less of how readers move through the pages; a consent banner for everyone, which costs every reader a click.

## Amendment 2027-01-02, publishing from Git

The founder asked that the site follow the repository without uploading files by hand.

- **Cloudflare builds and publishes each merge into `main`** (Workers Builds, free plan: 3,000 minutes a month, 20 minutes a build). The project that serves the site stays; only the repository is connected to it. The founder connects it and can disconnect it.
- **No credential in the repository or in GitHub Actions.** Cloudflare makes a token for its builds and keeps it. By default that token can edit more than this site (the Workers scripts and storage of the account, and the routes of all its domains); the founder can narrow it. The address and the analytics ID are build variables there.
- **Only `main`.** A build runs code from the repository next to that token, so branches and pull requests are not built.
- **A merge is now a publication.** The review of the pull request is the check before it; the workflow `site` runs the tests on the pull request, and Cloudflare does not wait for them on `main`.
- Alternatives: GitHub Actions with a Cloudflare token, which could wait for the tests but puts a credential that can publish into GitHub; a new Cloudflare Pages project, which means moving the domain for no gain; uploading by hand, as before, which still works.

## Consequences

- New: `pulldown-cmark` (MIT) for Markdown and `mermaid` (MIT, 3 MB, loaded only on pages with a diagram). Both are in the inventory.
- The address of the site is given when it is exported and is not in the repository.
- The domain, the connection to the repository and any cost stay with the founder; the repository has no credentials for them.
- Diagrams need JavaScript. Without it the reader sees the text of the diagram.
- The blog can use the same application or its own; decided when it is built.

## Alternatives

- **mdBook or another documentation generator.** Ready to use, but not laravel-rust, which the founder chose for the site, and the other pages would need a second tool.
- **Run the application on a server or in a container.** Costs money and needs updates, for pages that are the same for everyone.
- **Render the diagrams when exporting.** Needs a browser in the build; worth it when the site is built in CI.
