# Design

## Context

`add-bea-brand-identity` (archived) set up the branding:
- **Code:** `src/brand/BeaLogo.tsx` holds `BEA_MARK` (geometry data), `BeaMark` (inline SVG), `BeaLogo` (`inline` and `stacked` layouts, name as HTML text) and `SkaiCredit`.
- **Artwork:** `public/brand/bea-mark.svg` and the `bea-mark-64/180.png` icons, made with Playwright Chrome.
- **Test:** a unit test keeps the public SVG and `BEA_MARK` in step.

This change keeps that structure and replaces the name and the artwork. The SKAI Research Group logo, which the user supplied and which is on the group's website, has:
- heavy "SKAI" letters shading from navy (S) through blue (K, A) to cyan (I);
- an "A" with a small white graph (four nodes) inside it;
- "Research Group" in grey between two thin rules;
- in the glow variant, a blue-to-yellow swoosh.

## Goals / Non-Goals

**Goals:**
- Instantly read as part of the SKAI family, and stand out more than the BeA tile.
- Stay legible at 16 px (tab icon) and in the dark scheme.
- Make a future rename cheap: component and file names are app-neutral.

**Non-Goals:**
- No reuse or redrawing of the group's own logo file. The mark is a new drawing inspired by it, not a copy.
- No change to the footer, the palette or the layout.

## Decisions

**D1. Mark: the SKAI "A" turned into a graph, with an agent node.**
- **Drawing:**
  - a rounded tile filled with the SKAI gradient (navy `#10508f` → blue `#1f80bd` → cyan `#43b5e2`, diagonal);
  - a soft white highlight across the top for depth;
  - a white "A" drawn as thick edges from an apex node to two foot nodes;
  - a central agent node in SKAI yellow `#f5b82e`, with a white ring, linked to the three corners by thinner edges that also read as the A's crossbar.
- **Why:** the "A with a graph" is the SKAI logo's signature, and the yellow node gives the eye-catching accent (taken from the group's swoosh). It says "agent at the centre of a knowledge graph".
- *Alternatives considered:*
  - the letter "S" in a tile: generic;
  - the full "SKAI" word in the icon: illegible at 16 px.

**D2. Geometry as data, now with per-edge width and per-node colour.**
- `APP_MARK` lists the nodes `{cx, cy, r, fill, ring?}` and the edges `{a, b, width}`.
- The component and `public/brand/app-mark.svg` draw from the same numbers, and the unit test compares circles, lines (endpoints and widths) and gradient stops.
- The highlight is a plain decorative `ellipse`, so it is outside the compared geometry.

**D3. Wordmark as HTML text with a gradient fill.**
- "SKAI" is a `<span class="app-word">` at weight 900:
  - its fill is the gradient (`background: linear-gradient(...)`, `background-clip: text`, `color: transparent`);
  - a solid-colour fallback is applied with `@supports not (background-clip: text)`.
- "Knowledge Graph Agent" is grey (`--muted`), with medium weight and light tracking.
- **Stacked layout (account pages):** the subtitle sits between two thin rules, echoing "— Research Group —".
- **Dark scheme:** the gradient runs from `#5fb4ec` to `#7fd8f5`, so that the navy end does not vanish on the navy background.
- **Accessible name:** the visible text reads "SKAI Knowledge Graph Agent". The heading on the sign-in page and the header link's name stay exact.

**D4. Files and names.**
- `src/brand/BeaLogo.tsx` is replaced by `src/brand/AppLogo.tsx`, exporting `APP_MARK`, `AppMark`, `AppLogo` and `SkaiCredit`.
- The CSS classes become `.app-logo`, `.app-mark`, `.app-word` and `.app-subtitle`.
- `public/brand/bea-mark*` is replaced by `public/brand/app-mark.svg`, `app-mark-64.png` and `app-mark-180.png`, rendered with the same Playwright Chrome script as before.

**D5. Tests.**
- The existing branding unit and E2E tests are updated to the new name.
- A unit test is added for the "No trace of the former name" scenario: render the sign-in page, the chat and an admin page, and assert that "BeA" is absent from `document.body.textContent`. The E2E checks the title and the header link name.

## Risks / Trade-offs

- **[Risk]** The yellow node could look off-palette next to the blues. → It is the group's own swoosh colour and is used only for the single agent node. Check it in the 16–180 px sheet and in the screenshots.
- **[Risk]** `background-clip: text` is not supported. → A solid navy fallback is applied through `@supports`, and every target browser supports it anyway.
- **[Trade-off]** The product name "SKAI" in the header now repeats the group's name in the footer. → This is intended: the product carries the group's name, and the footer credits the group and its institution.
