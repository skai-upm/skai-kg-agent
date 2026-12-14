# Proposal

## Why

The platform is being renamed from "BeA Knowledge Graph Agent" to **SKAI Knowledge Graph Agent**, so that it carries the name of the SKAI Research Group that builds it. The current BeA logo, a tile with a generic graph, has no visual link to the group. The product needs a new, eye-catching logo that is clearly part of the SKAI family.

## What Changes

- **New name:** "SKAI Knowledge Graph Agent" everywhere the product is named:
  - tab title;
  - header link and its accessible name;
  - sign-in and password-change pages;
  - README.
- **New mark,** derived from the SKAI logo's signature "A" with a knowledge graph:
  - a rounded tile in the vivid SKAI gradient (navy → blue → cyan) with a soft highlight;
  - on it, a bold white "A" drawn as graph edges between three nodes (apex and two feet);
  - at its centre, a larger node in the warm yellow of the SKAI logo's swoosh, standing for the agent and linked to the three corners.
- **New wordmark:**
  - "SKAI" in heavy letters filled with the same navy-to-cyan gradient as the group's lettering;
  - beside it, or below it on the account pages, "Knowledge Graph Agent" in the grey of "Research Group".
- The tab icon, the iOS home-screen icon and the empty-chat illustration use the new mark.
- **Removed:**
  - the BeA artwork (`bea-mark.svg` and its PNGs);
  - the `BeaLogo` component, replaced by an app-neutral `AppLogo` so a future rename only touches text and artwork.
- **Unchanged:**
  - the SKAI Research Group footer credit;
  - the SKAI palette and font;
  - the rule that the header shows the product logo rather than the group's own logo image.

## Capabilities

### New Capabilities
<!-- None -->

### Modified Capabilities
- `app-branding`: the product name, header logo, account pages, product icon and dark-scheme legibility requirements change from BeA to SKAI Knowledge Graph Agent with the new logo.

## Impact

- **Frontend:**
  - `index.html`;
  - `src/brand/` (rename and redraw);
  - `src/App.tsx`, `src/pages/Login.tsx`, `src/pages/ChangePassword.tsx`, `src/chat/ChatPage.tsx`;
  - `src/index.css`;
  - `public/brand/`.
- **Tests:** `src/test/brand.test.tsx`, `src/test/auth.test.tsx`, `e2e/tests/journey.spec.ts`.
- **Docs:** root `README.md`. The repository name `bea-graphrag` and the compose project names stay as they are; they are not shown to users.
- **Main spec:** the `## Purpose` of `openspec/specs/app-branding/spec.md` names BeA. It is updated directly when this change is archived, because a delta cannot change a Purpose.
- No backend, API or agent behaviour changes.
