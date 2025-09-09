Overlay Cards – Session Notes

Objective
- Build an overlay card game UI to be used during role‑playing sessions.
- The game rules are secondary; core focus is smooth player interactions: draw, extra draw, exchange, etc.

In‑Progress
- Desktop overlay window with transparency and click‑through toggle (F8).
- FastAPI server stub with a WebSocket echo/ping for future multiplayer sync.

Open Issue
- The F8 “click‑through” toggle wasn’t working as expected. We will implement OS‑level click‑through on Windows and add a reliable hotkey.

Next Steps (high‑level)
- Fix the overlay click‑through (Windows API) and add a robust F8 hotkey.
- Add basic card actions (draw/extra draw/exchange) locally in the overlay.
- Define simple message types over WebSocket to sync player actions.

Updates
- Added a left tokens rail with a Strength token (3 charges). Clicking it draws a card and decrements the counter.

Planned
- Implement Agility token: choose color/suit, then click a card to replace it with a matching card.
