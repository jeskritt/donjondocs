# Third-Party Licenses

donjondocs is licensed under AGPL-3.0 (see `LICENSE`). This file
attributes the third-party assets vendored under `app/static/vendor/`.

## naturalcrit/homebrewery — `phb.standalone.css`

- **Path:** `app/static/vendor/homebrewery/phb.standalone.css`
- **License:** MIT — see `app/static/vendor/homebrewery/LICENSE`
- **Provenance:** see `app/static/vendor/homebrewery/README.md`
  (commit hash + fetch date + a note on the embedded fonts).

The stylesheet embeds its display fonts as base64 `@font-face` data URIs,
so no separate font binaries are vendored from this project.

## MCDM Productions, LLC — DRAW STEEL Creator License

- **Paths:** `data/draw_steel/*.json`
- **License:** DRAW STEEL Creator License (https://mcdm.gg/ds-license)
- **Provenance:** Normalized from the community-maintained [SteelCompendium/data-unified](https://github.com/SteelCompendium/data-unified) dataset (covering *Draw Steel: Heroes*, *Summoner*, and *Beastheart*) via `scripts/sync_draw_steel_data.py`.

DonjonDocs is an independent product published under the DRAW STEEL Creator License and is not affiliated with MCDM Productions, LLC. DRAW STEEL © 2024 MCDM Productions, LLC.
