# Tasks

## 0. Already implemented (retroactive verification)

- [x] 0.1 SKAI palette, font, header gradient, button, link and nav styles, user bubble, dark scheme and sign-in styling in `frontend/src/index.css`. Verify by grepping `index.css` for the four SKAI colour values and the font, and by checking light and dark screenshots in 5.2.
- [x] 0.2 Rename to "BeA Knowledge Graph Agent" in `App.tsx`, `Login.tsx`, `index.html` and `README.md`. Verify that `grep -r "Knowledge Graph Assistant"` finds nothing outside archived OpenSpec changes.

## 1. BeA mark and logo component

- [x] 1.1 Add `frontend/src/brand/BeaLogo.tsx`: an exported mark geometry constant (D1), an inline-SVG `BeaMark`, and `BeaLogo` with `inline` and `stacked` layouts, where the name is HTML text with "BeA" in bold (D2). Verify with `npx tsc -b`.
- [x] 1.2 Write `frontend/public/brand/bea-mark.svg` from the same geometry, and add a unit test that checks the public SVG and the component's constant draw the same nodes and edges. Verify that the test passes.
- [x] 1.3 Render `bea-mark-64.png` and `bea-mark-180.png` from the SVG with Playwright Chrome (D3), with a transparent outside, and commit them. Verify their size with `sips`, and check them by eye at 16, 32, 64 and 180 px.

## 2. Header, icons and title

- [x] 2.1 In `App.tsx`, replace the SKAI image and caption in the header with `<BeaLogo layout="inline">` inside the home link, named "BeA Knowledge Graph Agent, home". Remove the now-unused `.brand-name` and header pill styles (D6). Verify with a unit test that the header link has that name and that the header has no "SKAI Research Group" image.
- [x] 2.2 In `index.html`: SVG icon plus 64 px PNG fallback, 180 px apple-touch-icon, and title "BeA Knowledge Graph Agent". In `ChatPage.tsx`, the empty state shows `BeaMark`. Delete `skai-mark-64.png` and `skai-mark-180.png`. Verify that `grep` finds no reference to `skai-mark`, and that the chat tests pass.

## 3. Workspace footer

- [x] 3.1 Add the `app-footer` to `Layout`: the SKAI logo, the credit line and the link to https://skai.etsisi.upm.es/ in a new tab. Set fixed height and `flex: none`, the dark-scheme pill, and hide the text below 600 px (D4). Verify with a unit test for the footer on the chat page and an admin page (link `href`, `target="_blank"`, `rel` includes `noopener`).

## 4. Stand-alone account pages

- [x] 4.1 Add a shared `SkaiCredit` line. On `Login.tsx` and `ChangePassword.tsx`, use `<BeaLogo layout="stacked">` as the `h1` content, with `SkaiCredit` below the card (D5). Verify with unit tests that both pages have the heading "BeA Knowledge Graph Agent" and the SKAI credit link, and that neither shows the workspace footer.

## 5. Integration checks

- [x] 5.1 Extend the E2E journey: after sign-in, the title is "BeA Knowledge Graph Agent", the header link has the BeA name, and the footer credit is visible below the message box. Verify that `E2E_CHANNEL=chrome scripts/e2e.sh` passes in full.
- [x] 5.2 Take screenshots of the sign-in page, the chat (light and dark) and an admin page, and check the logo, the footer and that the chat stays usable. Then rebuild the dev backend (`docker compose up -d --build backend`) and confirm that `/login` serves the new title and `/brand/bea-mark.svg`.
- [x] 5.3 Update the README's description of the interface where it names the brand, if it does, and verify that `openspec validate add-bea-brand-identity` passes.
