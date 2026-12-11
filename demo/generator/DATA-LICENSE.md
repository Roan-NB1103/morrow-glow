# Data license of the generated demo data

- Status: **decided**. D005 decided on 2026-12-10 that the demo uses self-generated synthetic data, and named CC0-1.0 as the candidate data license. The founder confirmed CC0-1.0 on 2026-12-11.
- Scope: data files that `demo/generator/generate.py` writes (the `--out` directory).
- Not in scope: the generator's source code, tests and configuration. They are part of this repository and licensed under the [Apache License 2.0](../../LICENSE).

## CC0-1.0

Data produced by the generator is dedicated to the public domain under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (SPDX `CC0-1.0`), to the extent that it is protected at all.

Why CC0-1.0:

- The data is synthetic and made only by this project's generator. It copies no third-party dataset, so no third-party license or attribution applies.
- With CC0, users can copy the data into tutorials, tests, screenshots and their own projects without tracking attribution.
- The data holds no personal data, so there is nothing that a more restrictive license would need to protect.

The generator writes the license into every manifest (`data_license`) and into `SYNTHETIC-DATA.txt`. The data contains no third-party material: names are generated from syllables, and e-mail addresses use the reserved domain `example.com`.

Changing the license is a founder decision. The constants `DATA_LICENSE` and `DATA_LICENSE_URL` in `generate.py` would then change, and so would this file.
