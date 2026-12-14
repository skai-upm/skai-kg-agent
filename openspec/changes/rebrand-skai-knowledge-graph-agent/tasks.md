# Tasks

## 1. New mark and logo component

- [x] 1.1 Replace `src/brand/BeaLogo.tsx` with `src/brand/AppLogo.tsx`: `APP_MARK` (nodes with fill and optional ring, edges with width, highlight), `AppMark`, `AppLogo` (`inline` and `stacked`, "SKAI" gradient wordmark plus "Knowledge Graph Agent"; in the stacked layout, the subtitle sits between rules) and `SkaiCredit` (D1–D4). Update the imports in `App.tsx`, `Login.tsx`, `ChangePassword.tsx` and `ChatPage.tsx`. Verify with `npx tsc -b`.
- [x] 1.2 Write `public/brand/app-mark.svg` from `APP_MARK`, delete `bea-mark.svg`, and update `brand.test.tsx` to compare circles (position, radius, fill), lines (endpoints, width) and gradient stops. Verify that the test passes.
- [x] 1.3 Render `app-mark-64.png` and `app-mark-180.png` with Playwright Chrome, and delete the `bea-mark-*.png` files. Verify their size and alpha with `sips`, and check a 16/32/64/180 px sheet on light and dark backgrounds by eye.

## 2. Name, icons and styles

- [x] 2.1 `index.html`: title "SKAI Knowledge Graph Agent", and icons pointing to `app-mark.*`. `App.tsx`: header link named "SKAI Knowledge Graph Agent, home". `index.css`: replace the `.bea-*` rules with `.app-*` rules (gradient wordmark with the `@supports` fallback, dark-scheme gradient, subtitle rules). Verify that `grep -rn "BeA\|bea-mark\|Bea[LM]" frontend/src frontend/index.html` finds nothing.
- [x] 2.2 Update `auth.test.tsx` to the new name, and add a test that "BeA" does not appear on the sign-in page, the chat or an admin page. Verify that the whole frontend suite passes.

## 3. Docs

- [x] 3.1 Update the root `README.md` "Interface" bullet to the new name and logo. Verify with `grep -n "BeA" README.md` (no match).

## 4. Integration checks

- [x] 4.1 Update the E2E branding step: title "SKAI Knowledge Graph Agent", and a header link with that name. Verify that `E2E_CHANNEL=chrome scripts/e2e.sh` passes in full.
- [x] 4.2 Take screenshots of the sign-in page and the chat (light and dark) and of an admin page, and check that the logo is legible and eye-catching. Then rebuild the dev backend and confirm that `/login` serves the new title and that `/brand/app-mark.svg` returns 200 `image/svg+xml`.
- [ ] 4.3 At archive time, update the `## Purpose` of `openspec/specs/app-branding/spec.md` to name SKAI Knowledge Graph Agent, and verify that `openspec validate --specs --strict` passes.
