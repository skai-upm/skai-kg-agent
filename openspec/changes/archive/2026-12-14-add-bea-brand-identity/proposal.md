# Proposal

> Part of this change is a retroactive record. The SKAI visual style (palette, font, header gradient, sign-in styling) and the rename from "Knowledge Graph Assistant" to "BeA Knowledge Graph Agent" were implemented before this change was written, outside the OpenSpec workflow. They are listed under "Already implemented" and verified by task group 0. The BeA logo, the footer and the icons are new work.

## Why

The platform is now called **BeA Knowledge Graph Agent**, but the header still leads with the SKAI Research Group logo and shows the product name as a caption next to it, so the page reads as "SKAI" first. The product needs its own logo in the header. SKAI should keep a visible credit, as the research group behind the platform, but in a footer.

## What Changes

**Already implemented (retroactive):**
- **SKAI visual style:**
  - the palette taken from https://skai.etsisi.upm.es/: navy `#10508f`, blue `#1f80bd`, cyan `#43b5e2`, pale `#f2f9fd`;
  - the Helvetica Neue / Arial font;
  - a navy-to-cyan gradient line under the header;
  - SKAI colours for buttons, links, the active navigation item and the user's message bubbles;
  - a dark scheme with a navy background and cyan accent;
  - the sign-in page with a soft gradient background and a gradient edge on the card.
- **Name:** the platform is named "BeA Knowledge Graph Agent" in place of "Knowledge Graph Assistant".

**New in this change:**

- A new **BeA Knowledge Graph Agent logo** made for the platform:
  - a mark, a small knowledge-graph motif in the SKAI blue palette;
  - a wordmark, "BeA" plus "Knowledge Graph Agent".
- The **header** shows the BeA logo in place of the SKAI logo and the separate product-name caption. It still links to the chat home.
- A **footer** on every workspace page once signed in (chat, usage and admin pages), holding:
  - the SKAI Research Group logo;
  - the credit "SKAI Research Group · ETSI Sistemas Informáticos · Universidad Politécnica de Madrid", linking to https://skai.etsisi.upm.es/.
- The **sign-in page** and the **forced password-change page** lead with the BeA logo instead of the SKAI logo. The SKAI credit stays as a text line at the bottom of these pages. They are stand-alone pages outside the workspace, so the footer is not shown on them.
- The browser **tab icon**, the iOS home-screen icon and the empty-chat illustration use the BeA mark instead of the "A" cut out of the SKAI logo.
- The **tab title** becomes "BeA Knowledge Graph Agent", without the "SKAI ·" prefix.
- The SKAI colour palette and font stay as they are. BeA is a SKAI platform, so its logo uses the same blues.

## Capabilities

### New Capabilities
- `app-branding`: the product's name and logo, where they appear (header, sign-in page, tab icon and title, empty chat), and the credit to the SKAI Research Group in the signed-in footer.

### Modified Capabilities
<!-- None: no existing requirement covers the interface's branding. -->

## Impact

- **Frontend only:**
  - `frontend/src/App.tsx`: header brand and the new footer in the signed-in layout.
  - `frontend/src/pages/Login.tsx` and `frontend/src/pages/ChangePassword.tsx`.
  - `frontend/src/chat/ChatPage.tsx`: the empty-state mark.
  - `frontend/index.html`: icons and title.
  - `frontend/src/index.css`.
- **New assets** in `frontend/public/brand/`: the BeA mark as SVG, plus PNG icon sizes made from it.
- The SKAI-derived mark files `skai-mark-64.png` and `skai-mark-180.png` are no longer used and are removed.
- **Tests:** the frontend tests and the E2E journey check the header logo and the footer credit.
- No backend, API, data or agent behaviour changes. The backend image is rebuilt only because it serves the built frontend.
