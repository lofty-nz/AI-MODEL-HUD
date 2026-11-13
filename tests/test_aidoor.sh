#!/bin/bash
# Tests for aidoor (run on a PC where it's installed, as the hub's user, with sudo -n allowed).
# Uses a throwaway alpine container "door-test", the folders ~/ai-door-test and ~/ai-outbox/open-webui, and
# the saved folder door-test-files (the older way). The settings need "deny": ["/home/andrew/ai", ...].
A="sudo -n /usr/local/sbin/aidoor"
FAILS=0
ok()   { echo "  PASS  $1"; }
bad()  { echo "  FAIL  $1  -> $2"; FAILS=$((FAILS+1)); }
want() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "wanted '$2', got '$3'"; fi; }
inside() { docker exec door-test sh -c "$1" 2>&1; }

docker rm -f door-test >/dev/null 2>&1
docker run -d --rm --name door-test -v /srv/aidoors/door-test:/doors:ro,rslave alpine:latest sleep 3600 >/dev/null
sleep 1

echo "Open and close"
want "nothing open at the start" "" "$(inside 'ls /doors')"
$A open door-test ~/ai-door-test ro --by tester >/dev/null
want "a chosen folder appears inside the running container, named after it" "README.md bugs.csv" "$(inside 'ls /doors/ai-door-test' | tr '\n' ' ' | sed 's/ $//')"
inside 'echo x > /doors/ai-door-test/x.txt' >/dev/null
want "read-only door refuses writes" "no" "$( [ -e ~/ai-door-test/x.txt ] && echo yes || echo no)"
want "inside it shows as ro" "ro" "$(inside 'grep " /doors/ai-door-test " /proc/self/mountinfo' | awk '{print $6}' | cut -d, -f1)"
want "same folder again just updates its time" "Already open; its time is updated" "$($A open door-test ~/ai-door-test ro --until $(( $(date +%s) + 600 )) 2>&1)"
want "the other way while open is refused" "That door is already open the other way; close it first" "$($A open door-test ~/ai-door-test rw 2>&1)"
$A open door-test ~/ai-outbox/open-webui rw --by tester >/dev/null
inside 'echo from-container > /doors/open-webui/made-inside.txt'
want "read-write door: what the container writes is owned by you" "andrew" "$(stat -c %U ~/ai-outbox/open-webui/made-inside.txt 2>&1)"
want "list shows both doors" "2" "$($A list --json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["doors"]))')"
want "list knows the modes" "ro rw" "$($A list --json | python3 -c 'import json,sys; print(" ".join(sorted(d["mode"] for d in json.load(sys.stdin)["doors"])))')"
want "list knows the folders" "/home/andrew/ai-door-test /home/andrew/ai-outbox/open-webui" "$($A list --json | python3 -c 'import json,sys; print(" ".join(sorted(d["path"] for d in json.load(sys.stdin)["doors"])))')"
$A close door-test ai-door-test --by tester >/dev/null
$A close door-test open-webui --by tester >/dev/null
want "closed: gone from inside the container" "" "$(inside 'ls /doors')"
want "closed: nothing left on the host" "" "$(ls /srv/aidoors/door-test)"
want "closing a closed door is fine" "That door is already closed" "$($A close door-test ai-door-test 2>&1)"
mkdir -p ~/aidoor-t1/same ~/aidoor-t2/same
$A open door-test ~/aidoor-t1/same ro >/dev/null; $A open door-test ~/aidoor-t2/same ro >/dev/null
want "two folders with the same name get same and same-2" "same same-2" "$(inside 'ls /doors' | tr '\n' ' ' | sed 's/ $//')"
$A close door-test same >/dev/null; $A close door-test same-2 >/dev/null; rm -rf ~/aidoor-t1 ~/aidoor-t2
$A open door-test door-test-files ro >/dev/null
want "the older way (a saved folder's id) still works" "README.md bugs.csv" "$(inside 'ls /doors/door-test-files' | tr '\n' ' ' | sed 's/ $//')"
$A close door-test door-test-files >/dev/null
rm -f ~/ai-outbox/open-webui/made-inside.txt

echo "Time limit"
$A open door-test ~/ai-door-test ro --until $(( $(date +%s) + 2 )) >/dev/null
sleep 3
$A expire >/dev/null
want "expire closes a door whose time is up" "" "$(inside 'ls /doors')"
want "the log says why" "time up" "$(tail -1 /var/log/aidoor.log | python3 -c 'import json,sys; print(json.load(sys.stdin).get("reason"))')"

echo "Refusals"
want "unknown container" "nope isn't a container that may have doors" "$($A open nope door-test-files ro 2>&1)"
want "a name that isn't a folder path" "secrets isn't a folder (give its full path)" "$($A open door-test secrets ro 2>&1)"
case "$($A open door-test ~/.ssh ro 2>&1)" in *Hidden*) ok "can't open ~/.ssh";; *) bad "open ~/.ssh" "allowed";; esac
case "$($A open door-test ~/ai ro 2>&1)" in *"other programs' keys"*) ok "can't open ~/ai (on the never-share list)";; *) bad "open ~/ai" "allowed";; esac
case "$($A open door-test ~/ai/open-webui ro 2>&1)" in *"other programs' keys"*) ok "can't open a folder inside ~/ai";; *) bad "open ~/ai/open-webui" "allowed";; esac
case "$($A open door-test ~/Sandbox ro 2>&1)" in *"it contains"*) ok "can't open ~/Sandbox (it contains live TTR)";; *) bad "open ~/Sandbox" "allowed";; esac
case "$($A open door-test ~/Sandbox/ttr-rollback-20261110 ro 2>&1)" in *"other programs' keys"*) ok "can't open a TTR rollback copy (glob on the list)";; *) bad "open ttr-rollback" "allowed";; esac
case "$($A open door-test ~ ro 2>&1)" in *"Only folders inside"*) ok "can't open the whole home folder";; *) bad "open ~" "allowed";; esac
case "$($A open door-test /etc ro 2>&1)" in *"Only folders inside"*) ok "can't open /etc";; *) bad "open /etc" "allowed";; esac
case "$($A approve ~/.ssh 2>&1)" in *Hidden*) ok "can't approve ~/.ssh";; *) bad "approve ~/.ssh" "allowed";; esac
case "$($A approve ~/.config/aihub 2>&1)" in *Hidden*) ok "can't approve inside ~/.config";; *) bad "approve ~/.config/aihub" "allowed";; esac
case "$($A approve /etc 2>&1)" in *"Only folders inside"*) ok "can't approve /etc";; *) bad "approve /etc" "allowed";; esac
case "$($A approve ~ 2>&1)" in *"Only folders inside"*) ok "can't approve the whole home folder";; *) bad "approve ~" "allowed";; esac
case "$($A approve /srv/aidoors/door-test 2>&1)" in *"Only folders inside"*|*"doors folder"*) ok "can't approve the doors folder";; *) bad "approve doors folder" "allowed";; esac
mkdir -p ~/aidoor-swap-test && ln -sfn /etc ~/aidoor-link-test
case "$($A approve ~/aidoor-link-test 2>&1)" in *link*) ok "can't approve through a link";; *) bad "approve a link" "allowed";; esac
$A approve ~/aidoor-swap-test --id swap-test >/dev/null
rmdir ~/aidoor-swap-test && ln -sfn /etc ~/aidoor-swap-test
case "$($A open door-test swap-test ro 2>&1)" in *moved*|*link*) ok "saved folder swapped for a link: refused";; *) bad "swapped folder" "opened"; $A close door-test swap-test >/dev/null;; esac
case "$($A open door-test ~/aidoor-swap-test ro 2>&1)" in *link*) ok "a chosen path that is a link: refused";; *) bad "link path" "opened"; $A close door-test aidoor-swap-test >/dev/null;; esac
rm -f ~/aidoor-swap-test ~/aidoor-link-test
$A unapprove swap-test >/dev/null
want "no door was left open by the refusals" "" "$(inside 'ls /doors')"
want "bad door name on close" "No such door" "$($A close door-test '../x' 2>&1)"

echo "Restart and PCIe (read only; nothing restarted)"
$A can reboot; want "can reboot" "0" "$?"
case "$($A pcie 00:1c.0 read-max 2>&1)" in [0-9a-f]*) ok "PCIe read of the listed slot";; *) bad "pcie read" "$($A pcie 00:1c.0 read-max 2>&1)";; esac
case "$($A pcie 00:01.0 read-max 2>&1)" in *"No speed setting"*) ok "other slots refused";; *) bad "other slot" "allowed";; esac
case "$($A pcie 00:1c.0 set 9 2>&1)" in *"Use read-max"*) ok "silly speed refused";; *) bad "pcie set 9" "allowed";; esac

echo "sudo rules"
sudo -n -l /usr/local/sbin/aidoor list >/dev/null 2>&1; want "the hub may run aidoor list without a password" "0" "$?"

docker rm -f door-test >/dev/null 2>&1
echo
[ "$FAILS" = 0 ] && echo "ALL PASSED" || echo "$FAILS failed"
exit $FAILS
