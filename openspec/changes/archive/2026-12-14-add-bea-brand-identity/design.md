# Design

## Context

The frontend currently uses SKAI artwork in several places:
- **Header:** the SKAI wordmark (`/brand/skai-logo.png`), then a text caption with the product name.
- **Sign-in page:** the same SKAI wordmark above the title.
- **Forced password-change page:** the same card layout (`auth-page` / `auth-card`) without a logo.
- **Tab icon, iOS icon and empty-chat tile:** an "A" with a graph, cropped from the SKAI wordmark (`skai-mark-64.png` and `skai-mark-180.png`).

The SKAI palette (`--skai-navy`, `--skai-blue`, `--skai-cyan`, `--skai-gradient`) and the dark scheme are already defined in `index.css`.

The workspace layout is a full-height flex column: header, then `main`, which takes the rest of the height and scrolls its content. The chat grid fills `main` with `height: 100%`. Motivation is in proposal.md; required behaviour is in `specs/app-branding/spec.md`.

## Goals / Non-Goals

**Goals:**
- An original, simple BeA mark that reads at 16 px (tab icon) as well as at 64 px or more.
- One source of truth for the mark, used by the header, the account pages, the empty chat and the icons.
- A footer that never takes height away from the chat.

**Non-Goals:**
- No change to the colour palette, the font or the layout of the pages beyond the brand areas.
- No change to the SKAI artwork itself. The footer uses the existing `skai-logo.png` as it is.
- No light/dark variants of the PNG icons. Browser chrome and the OS draw those on their own backgrounds.

## Decisions

**D1. The mark: a rounded tile with a small knowledge graph.**
- **Tile:** a rounded square filled with the SKAI gradient (navy → blue → cyan, diagonal).
- **Graph:** white, on the tile. A larger central node (the agent) is linked to three smaller nodes, and one edge joins two of the outer nodes, so it reads as a graph rather than a star.
- **Why:** a solid tile keeps its contrast on light and dark backgrounds and at 16 px, and the graph says what the product does.
- *Alternatives considered:*
  - a "B" monogram: says nothing about knowledge graphs;
  - reusing the SKAI "A": that is the group's mark, which this change exists to separate from.

**D2. The mark is a hand-written SVG; the name is HTML text.**
- **The mark is SVG twice:**
  - `frontend/public/brand/bea-mark.svg`, for the icons;
  - an inline copy in a small `BeaLogo` React component, with the same geometry, used inside the app.
- **The name is HTML text** set next to the mark: "**BeA**" in bold, then "Knowledge Graph Agent".
  - The name uses the page font and the theme's text colours, so the dark scheme needs no second logo file.
  - It cannot go wrong through a font missing inside an SVG.
- **Two layouts:**
  - `inline` (mark left, name right), for the header;
  - `stacked` (mark above a larger name), for the account pages.
- *Alternative considered:* a single PNG wordmark. It would need a dark variant, and it blurs on high-density screens.

**D3. Icons.**
- **Tab icon:** `index.html` links `bea-mark.svg` as the icon (`type="image/svg+xml"`). A 64 px PNG is added as a fallback for browsers without SVG favicons.
- **iOS home-screen icon:** a 180 px PNG, because iOS does not use SVG icons.
- **How the PNGs are made:** rendered once from the SVG with the Playwright Chrome that the E2E setup already uses, then committed. They are not built at runtime and no image tool is added to the project.
- The tab title becomes "BeA Knowledge Graph Agent".

**D4. Workspace footer.**
- **Where:** the `Layout` component renders `<footer class="app-footer">` after `main`, so every workspace page gets it and the stand-alone pages do not.
- **Why the chat keeps its space:** the footer is a fixed-height item of the flex column (about 36 px, `flex: none`). `main` keeps `flex: 1; min-height: 0`, so the chat shrinks by the footer's height. The conversation still scrolls inside the thread, and the message box stays visible.
- **Content:**
  - the SKAI wordmark, 22 px high, alt "SKAI Research Group";
  - the credit line, "SKAI Research Group · ETSI Sistemas Informáticos · Universidad Politécnica de Madrid";
  - one link, `target="_blank" rel="noopener noreferrer"`, to https://skai.etsisi.upm.es/.
- **Dark scheme:** the SKAI logo sits on the white pill style that the header logo uses today.
- **Narrow screens:** the credit text is dropped below 600 px, leaving the logo link.

**D5. Account pages share one brand block.**
- `Login.tsx` and `ChangePassword.tsx` render:
  - `<BeaLogo layout="stacked">` in place of the SKAI image and the separate `h1`. The product name stays the page's `h1` for headings and accessibility.
  - a shared `SkaiCredit` text line under the card. On the sign-in page this replaces the current inline paragraph.

**D6. Clean-up.**
- `skai-mark-64.png` and `skai-mark-180.png` are deleted.
- `skai-logo.png` stays, for the footer.
- The `.brand-name` divider style and the header `.brand-logo` white pill are removed. The pill style moves to the footer logo.

**D7. Tests.**
- **Frontend unit tests:**
  - the header link is named "BeA Knowledge Graph Agent, home" and the header contains no image with alt "SKAI Research Group";
  - the footer link points to the SKAI website and opens in a new tab;
  - the sign-in page shows the BeA name as its heading, plus the SKAI credit.
- **E2E journey:**
  - the footer is visible on the chat page and below the message box;
  - the page title is "BeA Knowledge Graph Agent".

## Risks / Trade-offs

- **[Risk]** A hand-drawn mark may look amateurish next to SKAI's professional wordmark. → Keep the geometry minimal (one tile, four nodes, four edges), check it at 16, 32, 64 and 180 px in screenshots, and leave the asset easy to replace: one SVG plus the component's copy.
- **[Risk]** The SVG in `public/` and the inline component could drift apart. → The geometry lives in one exported constant used by the component. The public SVG is written from the same numbers, and a unit test compares them.
- **[Trade-off]** The footer takes about 36 px of height from the chat on every page. → The height is compact, and the side-panel toggles already let the user recover width.
