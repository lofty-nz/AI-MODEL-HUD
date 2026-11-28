# 01 — Remote Access to Apps

Status: claimed
Type: feature
From: Andrew (28 Nov 2026, "most important")
Blocked by:

## Andrew's idea (Coding Console, 2026-11-28)

Hi, can you add remote access to apps like coding console specifically? We'll set up tail scale short names for them in front of the TTR website address down the track, but can you set it up so that I can access them all through the AI Hub monitor on my phone, through Tailscale?

## What to build

Andrew opens the AI Hub on his phone over Tailscale (the https …tail07cae5.ts.net hub link). Today most Home tiles
point at `http://127.0.0.1:<port>` on the main PC or the server, so they don't open on the phone. After this
ticket, tapping a tile on the phone opens that app.

Decided with Andrew (28 Nov):
- **One private Tailscale https address per app**, made with `tailscale serve` on the PC the app runs on
  (only Andrew's own tailnet devices can reach it; nothing public, no Funnel).
- **Never exposed:** Money Trail (:8805), Discrepancy Finder real data (:8825), and anything else that is
  deliberately localhost-only because of private money data. Keep a clear "never remote" list in config.
- **Coding Console** already has its own door with a password login (console ticket 10, main PC listener :8843):
  its tile uses that door, not a new open address.
- The hub page works out whether it's opened on the PC itself or from another device and picks the tile's
  local or remote link. A tile with no remote link says it's PC-only instead of being a dead link.

## Notes for the agent

- Known trap: `tailscale serve` on the same port as an app has stolen the app's port after a reboot (server boot
  port race). Serve each app on its own separate https port (keep the table in config). Check the existing
  `tailscale serve status` on both PCs first and never remove existing serves.
- Hub code runs on BOTH PCs (the server is the main hub). Tiles live in the server's projects.json; launchers in
  ~/.config/aihub/config.json per PC. Keep config changes additive (an optional `remote` URL per tile).
- Making the serves is a script (e.g. `golive-remote.sh`) run after merge by the orchestrator/Andrew; tests never
  call tailscale.
- Run test suites under a memory cap: `timeout 600 systemd-run --user --scope -p MemoryMax=6G -p MemorySwapMax=0 -- …`

## Acceptance

- [ ] Tiles take an optional remote link; the hub uses it when opened from another device, the local link on the PC
- [ ] "Never remote" list: those tiles never get a remote link and the serve script refuses them
- [ ] Coding Console tile goes to its password door
- [ ] Serve script: one https port per app, safe to run twice, leaves existing serves alone, prints the table
- [ ] Tests for the link choice and the never-remote rule; full suite passes
- [ ] README / AI Hub guide: how to add an app to remote access

## Comments
- 2026-11-28 Coding Console: claimed for an agent run; worktree /home/andrew/Documents/aimon-t01, branch t01
