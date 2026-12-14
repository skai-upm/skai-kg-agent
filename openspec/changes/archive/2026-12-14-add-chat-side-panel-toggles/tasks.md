# Tasks

## 1. Toggles

- [x] 1.1 Add the panel state stored in `localStorage` (`kgp.chat.panels`), the two buttons (with `aria-pressed`, labels and titles) and conditional rendering in `ChatPage.tsx`, plus the grid variants and the narrow-screen rule in `index.css`. Verify with the `chat.test.tsx` test "hides and shows each side panel, and remembers the choice" and with `npx tsc -b`.

## 2. Integration check

- [x] 2.1 The E2E step "user: hides and shows the side panels, and the choice survives a reload" checks that the thread widens by more than 400 px, that the choice persists after a reload, and that at 800 px wide neither the panels nor the toggles are shown. Verify that it passes in `E2E_CHANNEL=chrome scripts/e2e.sh`.
