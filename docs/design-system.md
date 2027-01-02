# Design system

[日本語](design-system.ja.md)

![Sunrise over a tropical sea, with the name morrow glow](design-system/banner.jpg)

**Retro Tropical × Digital Sunrise.** Innovative, open, bright, reliable. Vivid colors are used, but they never fill the screen: reading comes first.

The values live in [`brand/brand.css`](../brand/brand.css), which the web UI and the website both use. This page says what they are for. Why it is built this way: [ADR-0030](adr/0030-design-system.md).

## Brand

| | |
|---|---|
| Name shown to people | MorrowGlow |
| Name of the repository, command and packages | `morrow-glow` |
| Logo font | Space Grotesk |
| UI font | Inter; Japanese in the system's font |
| Code font | JetBrains Mono |
| Default theme | Dark |
| Sign | [`brand/icon.svg`](../brand/icon.svg): the rising sun over the horizon, which is an arrow to tomorrow |

Five ideas: **Sunrise** (orange, light from below), **Ocean** (turquoise), **Horizon** (a line, a gradient), **Data flow** (lines from left to right) and **Tomorrow** (glow and empty space).

## Colors

About 60 % calm dark, 25 % turquoise, 10 % orange and 5 % pink. Never pure black.

| Token | Dark | Light | For |
|---|---|---|---|
| `--mg-bg` | `#101B2D` | `#F5F7F4` | Page |
| `--mg-surface` | `#16263B` | `#FFFFFF` | Card, a little lighter than the page |
| `--mg-surface-hover` | `#20354B` | `#EAF0F0` | Hover, second background |
| `--mg-border` | `#30465C` | `#DCE4E5` | Border |
| `--mg-text` | `#F4F7FA` | `#172536` | Heading, main text |
| `--mg-text-secondary` | `#B4C2D0` | `#526273` | Body, explanation |
| `--mg-text-muted` | `#8A9EB3` | `#5F6E7D` | Lines and marks of little weight |
| `--mg-primary` | `#FF7138` | `#C44721` | Main button, active item |
| `--mg-primary-hover` | `#FF925C` | `#A93820` | Main button under the pointer |
| `--mg-on-primary` | `#101B2D` | `#FFFFFF` | Text on the main button |
| `--mg-secondary` | `#20D6C5` | `#087788` | Link, focus, data flow, storage |
| `--mg-accent` | `#F45B9A` | `#B83270` | Gradients and rare emphasis only |

States, always beside a word and never by color alone:

| Token | Dark | Light |
|---|---|---|
| `--mg-success` | `#20D6C5` | `#087788` |
| `--mg-running` | `#FF925C` | `#A93820` |
| `--mg-warning` | `#F2C14E` | `#8A5A00` |
| `--mg-danger` | `#FF8088` | `#B3202C` |

Names of the brand's colors: Sunrise Orange `#FF7138`, Solar Orange `#FF925C`, Ember Orange `#D94F24`, Deep Ember `#A93820`, Tropical Turquoise `#20D6C5`, Ocean Blue `#16AFC2`, Lagoon `#087F91`, Aqua Mist `#8CECE0`, Horizon Pink `#F45B9A`, Coral Glow `#FF8C9D`, Magenta `#D946A8`, Deep Rose `#B83270`, Midnight Navy `#101B2D`, Deep Ocean `#16263B`, Slate Blue `#20354B`, Border Navy `#30465C`.

## Changed for contrast

Text needs 4.5:1 (WCAG 2.2, AA). Four given values were below it on one of the three backgrounds and moved along their own hue:

| Use | Given | Contrast | Now | Contrast |
|---|---|---|---|---|
| Light: main button, text in that color | `#D94F24` | 4.12 on white | `#C44721` | 4.92 |
| Light: link | `#087F91` | 4.09 on `#EAF0F0` | `#087788` | 4.55 |
| Light: muted | `#84919D` | 2.99 on `#F5F7F4` | `#5F6E7D` | 4.86 |
| Dark: muted | `#8294A8` | 4.04 on `#20354B` | `#8A9EB3` | 4.56 |

`--mg-primary` in light reaches 4.27 on `#EAF0F0`, and `--mg-accent` in dark 4.07 on `#20354B`: do not set small text in these pairs.

## Gradients and glow

| Token | Use |
|---|---|
| `--mg-gradient` (orange, pink, turquoise) | The thin line at the top of the web UI and under the website's opening; banner |
| `--mg-horizon` | Background of the sign-in page |
| `--mg-glow` | The main button under the pointer, dark only |

No gradient behind body text, tables or charts.

## Charts

Series use these colors in this order, on a card. The order matters: neighbours stay apart for color-blind readers. The smallest difference between neighbours, in simulated protanopia, deuteranopia and tritanopia, is 15.4 in dark and 14.3 in light (OKLab distance × 100; the target is 8). Each color has at least 3:1 against the card.

| | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Dark | `#F26A33` | `#16AFC2` | `#BF8F12` | `#5B8DEF` | `#E8508F` | `#9D6CF0` |
| Light | `#D94F24` | `#0090A0` | `#B98100` | `#3F6FD8` | `#B83270` | `#8E4EC6` |

Give two or more series a legend, and offer the numbers as a table.

In diagrams of the platform: sources orange, transformation pink, storage turquoise, analytics off-white (a grey line in light).

## Components

- **Main button**: for the main action, orange, weight 600. Other buttons have a border or nothing.
- **Card**: `--mg-surface` with a thin border.
- **Menu**: an icon and a word. The current page has an orange bar at the left, an orange icon and a faint orange background.
- **State**: a word in the state's color with a border, without a tinted background, which would lower the contrast.
- **Link in text**: turquoise and underlined.
- **Focus**: a turquoise ring.
- **Logs and the ontology graph** stay dark in both themes (`--mg-console`).

## Files

| File | Use |
|---|---|
| [`brand/brand.css`](../brand/brand.css) | All values |
| [`brand/icon.svg`](../brand/icon.svg) | Sign; drawn after a picture that the founder made with ChatGPT |
| [`brand/favicon.svg`](../brand/favicon.svg) | The sign for a browser tab: fewer, thicker lines that stay clear at 16 pixels |
| [`brand/logo.svg`](../brand/logo.svg) | Name as a picture, in the text's color; drawn after the banner |
| [`brand/fonts/`](../brand/fonts/) | The three fonts and their licenses (SIL OFL 1.1) |
| [`docs/design-system/banner.jpg`](design-system/banner.jpg) | README banner; made by the founder with ChatGPT (an AI-generated picture) |
| [`apps/site/public/hero.jpg`](../apps/site/public/hero.jpg) | Top of the website; made by the founder with ChatGPT (an AI-generated picture) |
| [`social-ja.jpg`](../apps/site/public/social-ja.jpg), [`social-en.jpg`](../apps/site/public/social-en.jpg) | Picture of a shared link, 1200 × 630: an AI-generated picture by the founder with the name and one line over it |
