"""Remote access to apps: which Home tile opens where when the hub is used from another device (the phone over
Tailscale), and the plan for golive-remote.sh's `tailscale serve` addresses.

- The table is remote.json next to this file (the same on both PCs): "pcs" (each PC's Tailscale name), "apps"
  (one private https port per app on the PC it runs on, never the app's own port), "doors" (apps with their own
  password door, such as Coding Console) and "never_remote" (kept on the PC only: private money data).
- A tile's remote link: nothing if it's never remote; else its door; else a "remote" set by hand in projects.json
  (https only); else its row in "apps". The page swaps it in for a 127.0.0.1 / localhost link, keeping the path.
- viewer(): which of the hub's PCs a browser is on (from the address it connected from), or None for any other
  device. Anything that came through a proxy (tailscale serve, Caddy) counts as another device.
- plan(): what to serve on one PC, given `tailscale serve status --json`. It only ever adds; a port that already
  serves something else is left alone.

Command line (golive-remote.sh): python3 remote.py plan "<PC name>" <status.json or -> [--table remote.json]
prints one tab-separated row per app: id, do (add | already | taken), local, remote, command.
"""
import ipaddress
import json
import os
import sys
import urllib.parse

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "remote.json")
PROXY_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "Tailscale-User-Login")


def load_table(path=TABLE):
    with open(path) as f:
        t = json.load(f)
    for k, empty in (("pcs", {}), ("apps", []), ("doors", {}), ("never_remote", [])):
        t.setdefault(k, empty)
    return t


def _never_sets(t):
    items = t.get("never_remote") or []
    return {x["id"] for x in items if x.get("id")}, {int(x["port"]) for x in items if x.get("port")}


def check_table(t):
    """Raises ValueError for a table golive-remote.sh mustn't use."""
    ids, ports = _never_sets(t)
    seen = {}
    for a in t.get("apps") or []:
        name = a.get("id")
        if not name or not isinstance(a.get("port"), int) or not isinstance(a.get("https"), int):
            raise ValueError(f"Each app needs an id, a port and an https port: {a}")
        if name in ids or a["port"] in ports:
            raise ValueError(f"{name} (port {a['port']}) is on the never remote list")
        if a.get("pc") not in (t.get("pcs") or {}):
            raise ValueError(f"{name}: {a.get('pc')} isn't one of the PCs in the table")
        if a["https"] == a["port"]:
            raise ValueError(f"{name}: the https port must be its own, not the app's port {a['port']}")
        key = (a["pc"], a["https"])
        if key in seen:
            raise ValueError(f"{name} and {seen[key]} both want https port {a['https']} on the {a['pc']}")
        seen[key] = name
    for name, url in (t.get("doors") or {}).items():
        if not str(url).startswith("https://"):
            raise ValueError(f"The door for {name} must be an https address")


def is_loopback(url):
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _port(url):
    try:
        return urllib.parse.urlsplit(url).port
    except ValueError:
        return None


def _local_links(p):
    return [x["url"] for x in p.get("places") or [] if x.get("kind") == "web" and is_loopback(x.get("url"))]


def never(p, t):
    """Whether this tile is kept on the PC only: on the list by id, or any web link on a never-remote port."""
    ids, ports = _never_sets(t)
    urls = [x.get("url") for x in p.get("places") or [] if x.get("kind") == "web"]
    return p.get("id") in ids or any(_port(u) in ports for u in urls)


def _app(p, t):
    return next((a for a in t.get("apps") or [] if a.get("id") == p.get("id")), None)


def link(p, t):
    """The tile's remote link, or None (never remote, or nothing set up)."""
    if never(p, t):
        return None
    door = (t.get("doors") or {}).get(p.get("id"))
    if door:
        return door
    hand = str(p.get("remote") or "")
    if hand:
        return hand if hand.startswith("https://") else None
    a = _app(p, t)
    host = (t.get("pcs") or {}).get(a["pc"]) if a else None
    return f"https://{host}:{a['https']}" if host else None


def served_port(p, t):
    """The local port the remote link stands in for: its table row's, else the tile's first local link's."""
    a = _app(p, t)
    if a:
        return a["port"]
    return next((_port(u) or 80 for u in _local_links(p)), None)


def pc_of(p, t):
    """The PC a tile's local link is on: its table row, else its program's or container's PC."""
    a = _app(p, t)
    if a:
        return a.get("pc")
    run = next((x.get("pc") for x in p.get("places") or [] if x.get("kind") == "run" and x.get("pc")), None)
    return run or (p.get("container") or {}).get("pc")


def annotate(items, t):
    """Copies of the projects with "remote" (or none), "remote_pc" and "never_remote" filled in for the page.
    t None (the table can't be read): no tile gets a remote link, not even one set by hand."""
    out = []
    for p in items:
        q = dict(p)
        for k in ("remote", "remote_port"):
            q.pop(k, None)
        if t is None:
            out.append(q)
            continue
        url = link(p, t)
        if url:
            q["remote"], q["remote_port"] = url, served_port(p, t)
        if never(p, t):
            q["never_remote"] = True
        pc = pc_of(p, t)
        if pc:
            q["remote_pc"] = pc
        out.append(q)
    return out


def viewer(ip, headers, cfg):
    """The name of the hub's PC the browser is on, or None for another device (phone, laptop, a proxy)."""
    if any(headers.get(h) for h in PROXY_HEADERS):
        return None
    ip = str(ip).removeprefix("::ffff:")
    try:
        if ipaddress.ip_address(ip).is_loopback:
            return cfg.get("name")
    except ValueError:
        return None
    if ip == cfg.get("lan_ip"):
        return cfg.get("name")
    for peer in cfg.get("peers") or []:
        if urllib.parse.urlsplit(peer.get("url") or "").hostname == ip:
            return peer.get("name")
    return None


def plan(t, pc, status):
    """One row per app on this PC: {"id", "do": add | already | taken, "local", "remote", "cmd"}."""
    check_table(t)
    host = (t.get("pcs") or {}).get(pc)
    if not host:
        raise ValueError(f"{pc} isn't one of the PCs in the table")
    web = (status or {}).get("Web") or {}
    tcp = (status or {}).get("TCP") or {}
    rows = []
    for a in t["apps"]:
        if a["pc"] != pc:
            continue
        local = f"http://127.0.0.1:{a['port']}"
        served = web.get(f"{host}:{a['https']}")
        proxies = {h.get("Proxy", "").rstrip("/") for h in ((served or {}).get("Handlers") or {}).values()}
        if served and proxies == {local}:
            do, cmd = "already", None
        elif served or str(a["https"]) in tcp:
            do, cmd = "taken", None
        else:
            do, cmd = "add", ["tailscale", "serve", "--bg", f"--https={a['https']}", local]
        rows.append({"id": a["id"], "do": do, "local": local, "remote": f"https://{host}:{a['https']}", "cmd": cmd})
    return rows


def main(argv):
    args = list(argv)
    table = TABLE
    if "--table" in args:
        i = args.index("--table")
        table = args[i + 1]
        del args[i:i + 2]
    if len(args) != 3 or args[0] != "plan":
        print('usage: remote.py plan "<PC name>" <status.json or -> [--table remote.json]', file=sys.stderr)
        return 2
    _, pc, status_file = args
    try:
        if status_file == "-":
            status = json.load(sys.stdin)
        else:
            with open(status_file) as f:
                status = json.load(f)
        rows = plan(load_table(table), pc, status)
    except (OSError, ValueError) as e:
        print(f"remote.py: {e}", file=sys.stderr)
        return 1
    for r in rows:
        print("\t".join([r["id"], r["do"], r["local"], r["remote"], " ".join(r["cmd"] or [])]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
