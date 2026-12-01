# 01 — Remote Access to Apps

Status: done
Verified: 2026-12-01 Andrew
Type: feature
From: Andrew (28 Nov 2026, "most important")
Blocked by:
Archived: 2026-12-01 Andrew
Number: 30-RA-01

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

- [x] Tiles take an optional remote link; the hub uses it when opened from another device, the local link on the PC
- [x] "Never remote" list: those tiles never get a remote link and the serve script refuses them
- [x] Coding Console tile goes to its password door
- [x] Serve script: one https port per app, safe to run twice, leaves existing serves alone, prints the table
- [x] Tests for the link choice and the never-remote rule; full suite passes
- [x] README / AI Hub guide: how to add an app to remote access

## Comments
- 2026-11-28 Coding Console: claimed for an agent run; worktree /home/andrew/Documents/aimon-t01, branch t01
- 2026-11-28 Coding Console agent: done in f11a939 + review fixes 54c4e1a. `remote.json` is the table (both PCs read it): `apps` (one private https port per app, port + 10000, never the app's own), `never_remote` (Money Trail :8805, Discrepancy Finder :8825, plus Statement teacher :8807, AliExpress Reader :8835 and Sharesies as money data: Andrew, say if any of those three should come off), `doors` (coding-console → https://cc.testtagrepair.co.nz/). `remote.py` gives each tile its remote link in /api/projects (never-remote tiles get none, even one set by hand), and /api/state says which PC the browser is on (`viewer`; through tailscale serve or Caddy counts as another device). The page keeps the 127.0.0.1 link on that PC, swaps in the remote link (same path) elsewhere, and shows PC ONLY instead of a dead link. Tests: tests/test_remote.py (37, incl. the page's link choice run in node). tests/test_door_files_tool.py has 1 failure that is already on main ("lists files in every door": the tool lists one level at a time since a63b6fa; the test wasn't updated). tests/test_aidoor.sh needs the installed aidoor, not run.
  Left for after the merge (nothing live was touched; only `tailscale serve status` was read):
  1. Copy remote.py, remote.json, aihub.py, web/index.html to the server and restart both hubs.
  2. On the main PC: `bash golive-remote.sh` (shows the table), then `bash golive-remote.sh live` (adds the 10 serves on ports 13001–18830, leaves the existing 8096/8443/8444 alone). The server has no 127.0.0.1-only tiles, so nothing to serve there today.
  3. Coding Console's door needs ticket 10's leftovers done (DNS, password, nice name `cc`) before its tile works from the phone.
  4. Some apps check the address they're opened by (dev servers, Invidious); if one refuses the Tailscale name, allow it in that app or take it out of remote.json. Not covered yet: the quick button's pop-up (quick.html) still uses the plain links.
- 2026-11-28 17:25 orchestrator: LIVE. remote.py/remote.json/aihub.py/web/index.html copied to the server (backups *.bak-20261128-remote), both hubs restarted, `golive-remote.sh live` added the 10 main-PC serves (14100-18830), old 8096/8443/8444 kept. Sushi Rain answers 403 over Tailscale (checks its address); Code Lens 502 when not running. Coding Console tile waits on ticket 10 cc DNS.
- 2026-12-01 Andrew (Coding Console): ✔ Verified working
- 2026-12-01 Andrew (Coding Console): archived this ticket (🗄 Archive)
