#!/usr/bin/env bash
# AI Model Monitor: start, stop and open it. Every program has a script like this one, with the same commands,
# and AI Hub's Start / Stop buttons run it.
#
#   ./run.sh           start it (if it isn't running) and open it
#   ./run.sh start     start it only
#   ./run.sh stop      stop it
#   ./run.sh status    say whether it's running (exit code 0 = running)
#   ./run.sh open      open it
#
# Made by ~/Sandbox/app-launchers/make.py; change the settings there, not here.

# ---- settings for this program ----
NAME='AI Model Monitor'
URL=''        # what "open" opens (a page in this folder, or an address)
PORT=        # running = something is listening on this port
UNIT=''        # the systemd --user service that runs it
CONTAINERS=''        # the Docker containers that run it
CMD=(python3 aimon_gui.py)        # else: the command, run in this folder
ENV=()
MATCH='python3 .*aimon_gui\.py'        # a window with no port: how to find it running
GUI=1        # 1 = it opens a window on this PC's screen
MEM=4G        # memory cap for CMD
WAIT=30        # seconds to wait for it to answer
# -----------------------------------

cd "$(dirname "$(readlink -f "$0")")" || exit 1
HERE="$PWD"
SLUG="app-$(basename "$HERE" | tr -c 'A-Za-z0-9_.\n-' '-')"   # the systemd name a started command runs under
LOG="$HOME/.local/state/app-launchers/$SLUG.log"
export PATH="$HOME/.local/bin:$PATH"

listening() { [ -n "$PORT" ] && ss -ltnH "sport = :$PORT" 2>/dev/null | grep -q .; }
ours() { systemctl --user is-active --quiet "$SLUG.scope" 2>/dev/null; }

running() {
  if [ -n "$UNIT" ]; then systemctl --user is-active --quiet "$UNIT"; return; fi
  if [ -n "$CONTAINERS" ]; then
    for c in $CONTAINERS; do
      [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] || return 1
    done
    return 0
  fi
  if [ -n "$PORT" ]; then listening; return; fi
  ours && return 0
  [ -n "$MATCH" ] && pgrep -f "$MATCH" >/dev/null
}

nothing_to_run() { [ -z "$UNIT$CONTAINERS$MATCH" ] && [ ${#CMD[@]} -eq 0 ]; }

do_start() {
  if nothing_to_run; then echo "$NAME is a page; there's nothing to start"; return 0; fi
  if running; then echo "$NAME is already running"; return 0; fi
  if [ -n "$UNIT" ]; then
    systemctl --user start "$UNIT" || { echo "$NAME didn't start (systemctl --user status $UNIT)"; return 1; }
  elif [ -n "$CONTAINERS" ]; then
    docker start $CONTAINERS >/dev/null || { echo "$NAME didn't start (docker start $CONTAINERS failed)"; return 1; }
  elif [ ${#CMD[@]} -gt 0 ]; then
    if [ "$GUI" = 1 ]; then
      export DISPLAY="${DISPLAY:-:0}" XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}"
      export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
    fi
    for e in "${ENV[@]}"; do export "$e"; done
    mkdir -p "$(dirname "$LOG")"
    systemctl --user reset-failed "$SLUG.scope" 2>/dev/null
    # its own group with a memory cap, so it keeps running after this script (and AI Hub) finish,
    # and Stop closes everything it started
    echo "--- $(date '+%F %T') ${CMD[*]}" >> "$LOG"
    setsid nohup systemd-run --user --scope --quiet --collect --unit="$SLUG" -p MemoryMax="$MEM" \
      -- "${CMD[@]}" >> "$LOG" 2>&1 < /dev/null &
    sleep 0.5
  else
    echo "$NAME has no start command; start it the usual way"; return 1
  fi
  # wait until it answers
  local i
  for ((i = 0; i < WAIT * 2; i++)); do
    if [ -n "$PORT" ]; then listening && break; else running && break; fi
    if [ $i -ge 4 ] && [ ${#CMD[@]} -gt 0 ] && [ -z "$UNIT$CONTAINERS" ] && ! ours; then
      echo "$NAME stopped straight away. Last lines of its log ($LOG):"
      tail -n 8 "$LOG"
      return 1
    fi
    sleep 0.5
  done
  if { [ -n "$PORT" ] && listening; } || { [ -z "$PORT" ] && running; }; then
    echo "$NAME is running${URL:+ — $URL}"
  else
    echo "$NAME is starting but hasn't answered yet${PORT:+ on port $PORT}"
  fi
}

do_stop() {
  if nothing_to_run; then echo "$NAME is a page; there's nothing to stop"; return 0; fi
  if ! running && ! ours; then echo "$NAME isn't running"; return 0; fi
  if [ -n "$UNIT" ]; then systemctl --user stop "$UNIT"
  elif [ -n "$CONTAINERS" ]; then docker stop $CONTAINERS >/dev/null
  else
    ours && systemctl --user stop "$SLUG.scope"
    # started some other way (an older start.sh, a terminal): stop whatever holds the port, or matches
    if [ -n "$PORT" ] && listening; then
      for pid in $(ss -ltnpH "sport = :$PORT" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u); do
        kill "$pid" 2>/dev/null
      done
    fi
    [ -n "$MATCH" ] && pkill -f "$MATCH" 2>/dev/null
  fi
  local i
  for ((i = 0; i < 30; i++)); do running || break; sleep 0.5; done
  if running; then echo "$NAME is still running"; return 1; fi
  echo "$NAME stopped"
}

do_open() {
  [ -z "$URL" ] && { echo "$NAME opens in its own window; nothing to open in a browser"; return 0; }
  local target="$URL"
  case "$target" in http://*|https://*) ;; *) target="file://$HERE/$URL" ;; esac
  xdg-open "$target" >/dev/null 2>&1 &
  echo "Opening $target"
}

case "${1:-}" in
  "")      do_start && do_open ;;
  start)   do_start ;;
  stop)    do_stop ;;
  restart) do_stop; do_start ;;
  status)  if nothing_to_run; then echo "$NAME is a page (nothing runs)"; exit 0
           elif running; then echo "$NAME is running"; exit 0
           else echo "$NAME is stopped"; exit 3; fi ;;
  open)    do_open ;;
  *)       sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
