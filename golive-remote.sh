#!/bin/bash
# Remote access to apps (remote-access-to-apps/01): one private Tailscale https address per app, on the PC it runs on.
# Run on each PC (the main PC and the server) after the merge, by Andrew or Claude:
#   bash golive-remote.sh          show the table: what would be added, what's already there (changes nothing)
#   bash golive-remote.sh live     add the missing ones with tailscale serve, then show the table
# The apps, their https ports and the never-remote list are in remote.json (remote.py checks it first and refuses
# a never-remote app or an https port that's the app's own). It only ever adds: existing serves are left alone,
# and a port already serving something else is skipped with a warning. Safe to run twice.
# Tailnet only (tailscale serve, never Funnel). If tailscale says "access denied": sudo tailscale set --operator=$USER
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PC=$(python3 -c "import json, os; print(json.load(open(os.path.expanduser('~/.config/aihub/config.json')))['name'])")
STATUS=$(mktemp)
trap 'rm -f "$STATUS"' EXIT

table() {
  tailscale serve status --json > "$STATUS"
  python3 "$HERE/remote.py" plan "$PC" "$STATUS"
}

show() {
  printf '\n== Remote access on the %s\n' "$PC"
  printf '%-18s %-8s %-24s %s\n' APP STATE LOCAL "REMOTE (tailnet only)"
  table | while IFS=$'\t' read -r id do local remote cmd; do
    case "$do" in
      add) what="missing" ;; already) what="served" ;; taken) what="TAKEN" ;; *) what="$do" ;;
    esac
    printf '%-18s %-8s %-24s %s\n' "$id" "$what" "$local" "$remote"
  done
  echo "TAKEN = that https port already serves something else; left alone (give the app another port in remote.json)."
}

live() {
  local rows
  rows=$(table)   # stops here (set -e) if remote.json is refused
  printf '%s\n' "$rows" | while IFS=$'\t' read -r id do local remote cmd; do
    [ "$do" = add ] || continue
    printf '\n== %s: %s -> %s\n' "$id" "$local" "$remote"
    $cmd
  done
  show
}

case "${1:-show}" in show) show ;; live) live ;; *) echo "usage: $0 [show|live]"; exit 1 ;; esac
