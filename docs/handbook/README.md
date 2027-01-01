# Handbook

The user handbook, in [Japanese](ja/src/SUMMARY.md) and [English](en/src/SUMMARY.md). Part 1 explains morrow-glow: each screen and the command line. Part 2 explains the basics of each step of data engineering and of the tools used, and links to their official documentation for current details. Part 3 leads into the source code.

[`apps/site`](../../apps/site/README.md) turns it into the website.

## For developers

- Both languages have the same pages, and every page is listed in its `SUMMARY.md`. `tools/knowledge_check.py --repository` checks this and every link.
- Change both languages in the same PR.
- A page of part 2 has: purpose, place in the whole, basics, use in morrow-glow, something to try (with where, which data, what it changes), the code, official documentation with the version in use.
- Update the version in a page when its pin changes, and the date in `introduction.md` when the links were checked again.
- `images/` serves both languages. Some are copies from the version page: a version's pictures stay as they were, the handbook's follow the screens.
