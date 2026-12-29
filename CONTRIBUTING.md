# Contributing

Thank you for your interest. This project is currently a **personal portfolio project** (Phase P in [`GRAND_DESIGN.md`](GRAND_DESIGN.md) §8), maintained by one person on a best-effort basis. Community governance will be added if the project gains users.

## What is welcome now

- **Issues:** bug reports, questions about the design, and proposals. Please include what you expected, what happened, and how to reproduce it.
- **Pull requests:** please open an issue first and wait for agreement on the approach. PRs may be declined to keep the scope manageable; this is not a judgment of the work.
- **Security problems:** do not open an issue — see [`SECURITY.md`](SECURITY.md).

There is no promised response time.

## Requirements for pull requests

- **Tests and evidence:** describe the commands you ran and their results. Changes without verification may be closed.
- **No secrets or real data:** never include credentials, tokens, real personal or customer data, employer material, or datasets whose license you have not checked.
- **Licensing:** contributions are accepted under the project license, Apache-2.0 (inbound = outbound). There is no CLA.
- **Developer Certificate of Origin (DCO):** every commit must be signed off, certifying the [DCO 1.1](https://developercertificate.org/):

  ```bash
  git commit -s -m "your message"
  ```

  The sign-off must be made by a human who has the right to submit the change.

  **Exemption:** commits by the repository owner, and by AI coding agents working under the owner's supervision (marked with a `Co-Authored-By` trailer), do not need a sign-off. The owner holds the rights to that work and takes responsibility for it by reviewing and accepting the pull request. Agents never add `Signed-off-by` on anyone's behalf. All other contributors must sign off.
- **Small, focused changes** with documentation updated where behavior changes.
- **CI must pass.** Run the same checks locally with `pre-commit run --all-files` (requires Docker for the secret-scanning and workflow-lint hooks). Before opening a pull request, also run `pre-commit run --hook-stage manual project-documents` (the document map [`docs/README.md`](docs/README.md) lists every document, links resolve, interfaces agree with [`interfaces.md`](docs/architecture/interfaces.md); CI runs it too). For Rust changes also run `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings` and `cargo test --workspace --locked`; `rust-toolchain.toml` makes rustup use the pinned toolchain.

## AI-assisted contributions

AI tools are allowed, including for code, tests and documentation, under these conditions:

- Say in the pull request that AI assistance was used and for what.
- You have reviewed, understood and tested the change, and you take responsibility for it. The DCO sign-off is yours, not the tool's.
- Do not submit generated changes or reports you have not verified. Unverified, untested or bulk-generated submissions will be closed.

The maintainer also works with AI coding agents; their commits carry a `Co-Authored-By` trailer, are reviewed and merged by the maintainer, and fall under the DCO exemption above.

## Conduct

Be respectful and constructive. Harassment or abuse is not tolerated; the maintainer may close discussions or block accounts. A formal Code of Conduct with an independent contact will be adopted when the project moves to community governance.
