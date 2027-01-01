# Handbook

The user handbook, a book for [mdBook](https://rust-lang.github.io/mdBook/) (0.5.4, MPL-2.0; approved by the founder on 2027-01-01 as a tool that only builds the documentation and is not shipped). Part 1 explains morrow-glow: each screen and the CLI. Part 2 explains the basics of each step of data engineering and of the tools used, and links to their official documentation for current details.

Japanese comes first ([`ja/`](ja/src/SUMMARY.md)); the English book follows once the content has settled.

## For developers

```sh
cargo install mdbook --version 0.5.4 --locked
mdbook serve docs/handbook/ja --open     # read and edit
mdbook build docs/handbook/ja            # target/handbook/ja, readable offline
```

- Every page is listed in `ja/src/SUMMARY.md` (checked by `tools/knowledge_check.py --repository`).
- A page of part 2 has: purpose, basics, its use in morrow-glow, something to try, official documentation with the version in use.
- Update the version in a page when its pin changes, and the date in `introduction.md` when the links were checked again.
- `ja/src/images` holds copies of pictures from the version page: a version's pictures stay as they were, the handbook's follow the screens.
