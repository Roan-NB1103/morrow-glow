# Generator demand, part 2: a yearly swing and short trends (2026-12-21)

PR: [#76](https://github.com/Roan-NB1103/morrow-glow/pull/76). Part 2 of 3, stacked on part 1 ([#75](https://github.com/Roan-NB1103/morrow-glow/pull/75)); part 3 turns `[demand]` on in the demo's configuration.

## Why

The founder asked on 2026-12-21 for a random seasonal weighting per product and, if possible, short random trends, on top of the long-sellers and holidays of part 1.

## What

- Five more `[demand]` fields: `seasonal_amplitude_per_mille`, `long_seller_amplitude_per_mille`, `spike_per_mille`, `spike_days` and `spike_uplift_per_mille`.
- A product's weight on a day is its base weight × its yearly swing × its short trend. Each product draws its swing and peak day from its own random stream; the swing is a triangle wave over the year, in integer arithmetic.
- Products that are not long-sellers start a trend with `spike_per_mille` chance per day, lasting 1 to `spike_days` days. Long-sellers have a smaller swing and no trends.
- Without `[demand]` the output is unchanged.

## Evidence

- `python3 -m unittest discover -s demo/generator/tests`: 76 tests OK on Python 3.11, 3.12, 3.13 and 3.14.
- The one-year simulation checks that a product sells more than 1.4 times as much within 30 days of its peak as within 30 days of the opposite day, and that trend days sell more than twice the other days. With uniform weights and no holidays patched in, all five property tests fail.
- `python3 demo/generator/generate.py schema` equals the committed JSON Schema; `ruff check` and `ruff format --check` with `demo/ruff.toml` pass; `pre-commit run --all-files` passed.

## Limitations

- The swing is a triangle wave with one peak a year. The existing weekday pattern changes the number of orders, not which products they buy.
- Trends are independent per product.
