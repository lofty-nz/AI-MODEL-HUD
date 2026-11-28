"""What aimon and AI Hub both need: reading Docker containers, Ollama models and memory, and
starting and stopping them. No GTK in here, so a headless service can import it."""
import datetime
import fcntl
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

OLLAMA = "http://127.0.0.1:11434"
COMFY = "http://127.0.0.1:8188"
MIB, GIB = 1024 ** 2, 1024 ** 3
COMFY_LOADED = GIB       # ComfyUI's CUDA context alone takes a few hundred MB; above 1 GB it has a model loaded

# Plain-English names and where to use each row, by row key: {"title": "Qwen3.5 vision", "use": "<web page>"}.
# One file per PC (the same container name means different things on each PC), written by hand.
NAMES = os.path.expanduser("~/.config/aimon/names.json")
WORK_GPU = 10    # % of a graphics card a container's programs use that counts as working
WORK_CPU = 0.8   # CPU cores a container uses (averaged since the last reading) that count as working

# What each row is for ("quick chat", "text to image"), by row key. One file per PC, shared by the
# panel and the AI Hub, so a ✎ change in either shows in both.
LABELS = os.path.expanduser("~/.config/aimon/labels.json")
LABEL_MAX = 60
LABEL_IDEAS = ["quick chat", "complex chat", "text to image", "image to text", "reads documents",
               "document search", "speech to text", "chat website", "runs the chat models", "not AI"]


def read_labels():
    try:
        with open(LABELS) as f:
            labels = json.load(f)
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in labels.items() if v} if isinstance(labels, dict) else {}


def set_label(key, text):
    """Saves (or with empty text, removes) a row's label. Returns the label as saved."""
    key = str(key or "").strip()
    if not key:
        raise ValueError("Which row?")
    text = " ".join(str(text or "").split())[:LABEL_MAX]
    os.makedirs(os.path.dirname(LABELS), exist_ok=True)
    with open(LABELS + ".lock", "w") as lock:   # the panel and the hub may both write
        fcntl.flock(lock, fcntl.LOCK_EX)
        labels = read_labels()
        if text:
            labels[key] = text
        else:
            labels.pop(key, None)
        tmp = LABELS + ".tmp"
        with open(tmp, "w") as f:
            json.dump(dict(sorted(labels.items())), f, indent=1, ensure_ascii=False)
        os.replace(tmp, LABELS)
    return text

def http_json(url, body=None, timeout=2, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read()
    return json.loads(text) if text.strip() else None


STRATA_KEY = os.path.expanduser("~/.config/strata/api_key")


def strata_status(port):
    """Strata answers one question at a time. Its /status says whether it's busy and how many wait:
    {"busy", "queued", "phase", ...}, or None when it can't be read. Apps check the row before asking."""
    try:
        with open(STRATA_KEY) as f:
            key = f.read().strip()
        st = http_json(f"http://127.0.0.1:{port}/status", timeout=1, headers={"Authorization": f"Bearer {key}"})
    except (OSError, ValueError):
        return None
    return {"busy": bool(st.get("busy")), "queued": int(st.get("queued") or 0), "phase": str(st.get("phase") or "")} \
        if isinstance(st, dict) else None


def run(cmd, timeout):
    """Output of a command; raises RuntimeError with its last line of error output if it fails."""
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        lines = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"{cmd[0]} exited with {r.returncode}")
    return r.stdout


def read_containers():
    """Every Docker container, running or not."""
    out = run(["docker", "ps", "-a", "--no-trunc", "--format",
               "{{.ID}}\t{{.Names}}\t{{.Image}}\t{{.State}}\t{{.Status}}"], timeout=5)
    containers = []
    for line in out.splitlines():
        cid, name, image, state, status = (line.split("\t") + [""] * 5)[:5]
        containers.append({"id": cid, "name": name, "image": image, "state": state, "status": status,
                           "starting": "health: starting" in status, "port": None})
    if containers:
        # docker ps lists ports only while a container runs; its port bindings are there either way.
        out = run(["docker", "inspect", "-f", "{{.Id}} {{json .HostConfig.PortBindings}}"]
                  + [c["id"] for c in containers], timeout=5)
        bindings = dict(line.split(" ", 1) for line in out.splitlines())
        for c in containers:
            bound = json.loads(bindings.get(c["id"], "null")) or {}
            ports = [b for bs in bound.values() for b in bs or [] if b.get("HostPort")]
            c["port"] = ports[0]["HostPort"] if ports else None
            c["bind"] = ports[0].get("HostIp") or "0.0.0.0" if ports else None
    return sorted(containers, key=lambda c: c["name"])


def serves_web_page(port):
    """True if the port answers with an HTML page, False if with something else, None if it doesn't answer (yet)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            return r.headers.get_content_type() == "text/html"
    except urllib.error.HTTPError as e:
        return e.headers.get_content_type() == "text/html"
    except OSError:
        return None


def container_ram(cid):
    """System memory a container's processes have allocated. File cache is left out: Ollama's model
    files stay cached after loading to the GPU, which would count the whole model again."""
    try:
        with open(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/memory.stat") as f:
            stat = dict(line.split() for line in f)
        return int(stat["anon"]) + int(stat.get("shmem", 0))
    except (OSError, ValueError, KeyError):
        return None


def read_names():
    try:
        with open(NAMES) as f:
            names = json.load(f)
        return names if isinstance(names, dict) else {}
    except (OSError, ValueError):
        return {}


def pid_container(pid):
    """The Docker container id a process belongs to, or None."""
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            m = re.search(r"docker-([0-9a-f]{64})\.scope", f.read())
        return m and m[1]
    except OSError:
        return None


def read_gpu_work():
    """{container id: % of a card its programs are using right now} from nvidia-smi pmon (fast, ~0.05 s)."""
    try:
        out = run(["nvidia-smi", "pmon", "-c", "1", "-s", "u"], 5)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return {}
    per = {}
    _pid_sm.clear()
    for line in out.splitlines():
        parts = line.split()
        if line.startswith("#") or len(parts) < 4 or parts[3] == "-":
            continue
        try:
            sm = float(parts[3])
        except ValueError:
            continue
        _pid_sm[parts[1]] = max(_pid_sm.get(parts[1], 0), sm)
        cid = pid_container(parts[1])
        if cid:
            per[cid] = max(per.get(cid, 0), sm)
    return per


_cpu_seen = {}   # container id -> (time, CPU microseconds used so far)
_pid_sm = {}     # pid -> % of a card it is using, from the last read_gpu_work()
_pid_vram = {}   # pid -> bytes of VRAM it holds (CUDA programs only), from the last read_gpu()


def container_cpu(cid):
    """CPU cores a container used on average since the last call (None the first time)."""
    try:
        with open(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/cpu.stat") as f:
            usage = int(f.readline().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    now = time.monotonic()
    prev = _cpu_seen.get(cid)
    _cpu_seen[cid] = (now, usage)
    if not prev or now - prev[0] < 0.5:
        return None
    return (usage - prev[1]) / 1e6 / (now - prev[0])


def read_gpu():
    """(used, total) VRAM in bytes over all cards, or None without nvidia-smi, and the VRAM each container holds."""
    try:
        cards = run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], 5)
        apps = run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"], 5)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return None, {}
    used = total = 0
    for line in cards.strip().splitlines():
        u, t = line.split(",")
        used, total = used + float(u) * MIB, total + float(t) * MIB
    per = {}
    _pid_vram.clear()
    for line in apps.strip().splitlines():
        pid, mem = [x.strip() for x in line.split(",")]
        try:
            _pid_vram[pid] = _pid_vram.get(pid, 0) + float(mem) * MIB
        except ValueError:
            pass
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                m = re.search(r"docker-([0-9a-f]{64})\.scope", f.read())
            mem = float(mem) * MIB
        except (OSError, ValueError):   # the process ended, or "[N/A]"
            continue
        if m:
            per[m[1]] = per.get(m[1], 0) + mem
    return (used, total), per


def read_ram():
    """(used, total) system memory in bytes."""
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":")
            info[k] = int(v.split()[0]) * 1024
    return info["MemTotal"] - info["MemAvailable"], info["MemTotal"]


def unloads_in(expires_at):
    """How long Ollama will keep a model, from its expires_at (nanosecond ISO time)."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?", expires_at or "")
    if not m:
        return "loaded"
    when = datetime.datetime.fromisoformat(m[1] + ("+00:00" if m[2] in (None, "Z") else m[2]))
    left = (when - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    if left > 365 * 86400:   # keep_alive -1, which START uses
        return "loaded · stays until stopped"
    return f"loaded · unloads in {max(1, round(left / 60))} min"


def disk_size(b):
    return f"{b / 1e9:.1f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB"


def ollama_base(host):
    """URL of the Ollama API a container publishes on this machine (falls back to the standard port)."""
    return f"http://127.0.0.1:{host['port']}" if host and host.get("port") else OLLAMA


def ollama_rows(chat, host):
    """One row per installed Ollama model, loaded or not, as seen by the Ollama container `host`.
    There can be several Ollama containers (one per graphics card); each gets its own rows. The one on
    the standard port keeps the plain "ollama:<model>" keys. `chat` is the Open WebUI container, if there
    is one, whose page the standard Ollama's models link to (that's the Ollama Open WebUI chats through)."""
    base = ollama_base(host)
    main = base == OLLAMA
    tags = http_json(f"{base}/api/tags")["models"]
    loaded = {m["name"]: m for m in http_json(f"{base}/api/ps")["models"]}
    rows = []
    for m in sorted(tags, key=lambda m: m["name"]):
        ps = loaded.get(m["name"])
        rows.append({"key": f"ollama:{m['name']}" if main else f"ollama@{host['name']}:{m['name']}",
                     "kind": "ollama", "model": m["name"], "base": base,
                     "name": m["name"].removesuffix(":latest"), "sub": unloads_in(ps.get("expires_at")) if ps
                     else f"{disk_size(m['size'])} on disk", "state": "on" if ps else "off",
                     "vram": ps and ps["size_vram"], "ram": ps and ps["size"] - ps["size_vram"],
                     "tip": f"Ollama model {m['name']}\n{m['details'].get('parameter_size', '')} "
                            f"{m['details'].get('quantization_level', '')}".strip(), "level": 1})
        if chat and main and "bert" not in m["details"].get("family", ""):   # embedding models can't chat
            rows[-1].update(url=f"http://127.0.0.1:{chat['port']}/?model={urllib.parse.quote(m['name'])}",
                            web_host=chat["name"], web_port=chat["port"])
    return rows


def ollama_disk_rows(host):
    """Rows for the models a stopped Ollama container has on disk (read from its model folder), so they
    still show and can be STARTed (that starts the container first). [] if the folder can't be read."""
    try:
        out = run(["docker", "inspect", "-f", '{{range .Mounts}}{{.Destination}}\t{{.Source}}{{"\\n"}}{{end}}',
                   host["id"]], timeout=5)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return []
    src = next((s for d, s in (l.split("\t", 1) for l in out.splitlines() if "\t" in l) if d == "/root/.ollama"), None)
    top = os.path.join(src or "", "models", "manifests")
    if not src or not os.path.isdir(top):
        return []
    main = ollama_base(host) == OLLAMA
    rows = []
    for dirpath, _, files in os.walk(top):
        for tag in files:
            repo = os.path.relpath(dirpath, top).split(os.sep)   # registry.ollama.ai/library/qwen3 or hf.co/user/repo
            name = ("/".join(repo[2:]) if repo[:2] == ["registry.ollama.ai", "library"] else "/".join(repo)) + f":{tag}"
            try:
                with open(os.path.join(dirpath, tag)) as f:
                    size = sum(l.get("size", 0) for l in json.load(f).get("layers", []))
            except (OSError, ValueError, AttributeError):
                size = 0
            rows.append({"key": f"ollama:{name}" if main else f"ollama@{host['name']}:{name}",
                         "kind": "ollama", "model": name, "base": ollama_base(host), "runner_off": host["name"],
                         "name": name.removesuffix(":latest"), "state": "off", "vram": None, "ram": None, "level": 1,
                         "sub": f"{disk_size(size)} on disk · {host['name']} is stopped",
                         "tip": f"Ollama model {name}\nSTART starts {host['name']} first, then loads it"})
    return sorted(rows, key=lambda r: r["model"])


# AI programs that aren't Docker containers, per PC: ~/.config/aimon/apps.json, written by hand. A list of
#   {"key": "app:parakeet", "name": "parakeet", "group": "voice",
#    "exe": "/usr/bin/handy", "start": ["/usr/bin/handy", "--start-hidden"],   # a desktop program, or
#    "service": "chook-finder.service",                                      # a systemd --user service
#    "worker": "--transcribe-worker",   # a child process with this argument = its model is loaded
#    "vram_need_gb": 0.8,               # warn when the cards have less free than this and it isn't loaded
#    "control": false,                  # no START/STOP (stream services: stopping them breaks the stream)
#    "note": "what the sub line says while it runs"}
# Titles and use-links come from names.json like every other row.
APPS = os.path.expanduser("~/.config/aimon/apps.json")
APP_SKIP_ARGS = ("-f", "--transcribe-file", "--list-models", "--list-devices", "--help", "-h")


def read_apps():
    try:
        with open(APPS) as f:
            apps = json.load(f)
    except (OSError, ValueError):
        return []
    return [a for a in apps if isinstance(a, dict) and a.get("key") and (a.get("exe") or a.get("service"))] \
        if isinstance(apps, list) else []


def _procs():
    """{pid: (ppid, argv, rss bytes, CPU ticks)} for this user's processes."""
    out, uid, page = {}, os.getuid(), os.sysconf("SC_PAGE_SIZE")
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
            with open(f"/proc/{pid}/stat") as f:
                stat = f.read().rsplit(")", 1)[1].split()
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
            out[pid] = (stat[1], argv, int(stat[21]) * page, int(stat[11]) + int(stat[12]))
        except (OSError, IndexError, ValueError):
            continue
    return out


def _tree(procs, roots):
    """roots and all their descendants."""
    pids, todo = set(), list(roots)
    while todo:
        p = todo.pop()
        if p in procs and p not in pids:
            pids.add(p)
            todo += [c for c, v in procs.items() if v[0] == p]
    return pids


def _app_pids(app, procs, units):
    """The pids of a running app (empty if it isn't running)."""
    if app.get("service"):
        u = units.get(app["service"], {})
        if u.get("ActiveState") not in ("active", "activating", "reloading"):
            return set()
        try:
            with open(f"/sys/fs/cgroup{u.get('ControlGroup', '')}/cgroup.procs") as f:
                return {p.strip() for p in f if p.strip()}
        except OSError:
            return _tree(procs, [u.get("MainPID")]) if u.get("MainPID") not in (None, "0") else set()
    exe = app["exe"]
    mains = [p for p, (pp, argv, _, _) in procs.items()
             if argv and argv[0] in (exe, os.path.basename(exe)) and not any(a in APP_SKIP_ARGS for a in argv[1:])
             and not (app.get("worker") and app["worker"] in argv)
             and not (pp in procs and procs[pp][1][:1] == argv[:1])]   # not a child of another copy
    return _tree(procs, mains)


def _units(apps):
    names = [a["service"] for a in apps if a.get("service")]
    if not names:
        return {}
    try:
        out = run(["systemctl", "--user", "show", "-p", "Id,ActiveState,SubState,MainPID,ControlGroup"] + names, 5)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return {}
    units = {}
    for block in out.strip().split("\n\n"):
        u = dict(l.split("=", 1) for l in block.splitlines() if "=" in l)
        if u.get("Id"):
            units[u["Id"]] = u
    return units


_app_cpu = {}   # app key -> (time, CPU ticks so far)


def app_rows(gpu_free=None):
    """One row per AI program in apps.json. gpu_free = free bytes on the cards, for the VRAM warning."""
    apps = read_apps()
    if not apps:
        return []
    procs, units, hz = _procs(), _units(apps), os.sysconf("SC_CLK_TCK")
    rows = []
    for a in apps:
        pids = _app_pids(a, procs, units)
        on = bool(pids)
        kind = f"service {a['service']}" if a.get("service") else f"program {a['exe']}"
        row = {"key": a["key"], "kind": "app", "name": a.get("name") or a["key"].split(":", 1)[-1],
               "app": a, "app_group": a.get("group"), "control": a.get("control", True) is not False,
               "state": "on" if on else "off", "vram": None, "ram": None, "level": 0,
               "sub": "not running", "tip": f"AI program, not a container\n{kind}"}
        if a.get("service") and units.get(a["service"], {}).get("ActiveState") == "failed":
            row["sub"] = "failed (see journalctl --user -u " + a["service"] + ")"
        rows.append(row)
        if not on:
            continue
        row["ram"] = sum(procs[p][2] for p in pids if p in procs)
        row["vram"] = sum(_pid_vram.get(p, 0) for p in pids) or None
        ticks, now = sum(procs[p][3] for p in pids if p in procs), time.monotonic()
        prev = _app_cpu.get(a["key"])
        _app_cpu[a["key"]] = (now, ticks)
        cpu = (ticks - prev[1]) / hz / (now - prev[0]) if prev and now - prev[0] >= 0.5 else None
        sm = max((_pid_sm.get(p, 0) for p in pids), default=0)
        row["work"] = (f"using the graphics card ({sm:.0f}%)" if sm >= WORK_GPU else
                       f"using the CPU ({cpu:.1f} cores)" if cpu is not None and cpu >= WORK_CPU else None)
        sub = a.get("note") or "running"
        if a.get("worker"):
            loaded = any(a["worker"] in procs[p][1] for p in pids if p in procs)
            row["model_loaded"] = loaded
            need = float(a.get("vram_need_gb") or 0) * GIB
            sub = ("model loaded" if loaded else
                   f"⚠ graphics card full ({(gpu_free or 0) / GIB:.1f} GB free): the model can't load"
                   if need and gpu_free is not None and gpu_free < need else
                   a.get("note") or "model loads when it's used")
        row["sub"] = sub
    return rows


def group_of(row):
    """Which group a row belongs to: chat, image, voice, music, docs, camera, or None for non-AI rows."""
    if row["kind"] == "app":
        return row.get("app_group")
    if row["kind"] == "ollama":
        return "chat"   # Ollama models are the chat backend (some also understand images)
    if row["kind"] == "comfy":
        return "image"  # ComfyUI's "Image models" row
    image, name = (row.get("image") or "").lower(), (row.get("name") or "").lower()
    if any(w in image or w in name for w in ("docling", "anydoc")):
        return "docs"   # reads documents and pictures of them into text
    if name == "voice-switch":
        return "voice"
    if name.startswith("buildx_") or "buildkit" in image:
        return None     # Docker's image builder (it's named after what it builds)
    if any(w in name for w in ("strata", "llama-pd", "webui")):   # Strata's/Jev's links, the chat site redirect
        return "chat"
    if any(w in image for w in ("comfyui", "a-eye", "flux", "diffusion", "sdxl", "stable-diffusion")):
        return "image"
    if any(w in image for w in ("kokoro", "chatterbox", "whisper", "tts", "speech", "voice", "audio")):
        return "voice"
    if any(w in image for w in ("ace-step", "music", "suno", "bark", "audiocraft")):
        return "music"
    if any(w in image for w in ("ollama", "open-webui", "strata", "jev", "llama", "qwen")):
        return "chat"
    return None


def read_rows(web):
    """Every row in the panel, top to bottom. Raises RuntimeError or OSError when Docker can't be reached.

    `web` maps container names to whether they serve a web page. Running containers not in it yet are
    checked and added; a stopped one that has never been checked gets a link, in case it does."""
    containers = read_containers()
    gpu_tot, gpu_per = read_gpu()
    gpu_work = read_gpu_work()
    for c in containers:
        if c["state"] == "running" and c["port"] and c["name"] not in web:
            page = serves_web_page(c["port"])
            if page is not None:
                web[c["name"]] = page
    chat = next((c for c in containers if "open-webui" in c["image"] and c["port"]), None)
    rows = []
    for c in containers:
        on = c["state"] == "running"
        vram = gpu_per.get(c["id"])
        status = c["status"].replace(" (healthy)", "")
        rows.append({"key": f"docker:{c['name']}", "kind": "docker", "name": c["name"], "image": c["image"],
                     "id": c["id"], "bind": c.get("bind"),
                     "sub": f"{status} · :{c['port']}" if on and c["port"] else status,
                     "state": "busy" if c["starting"] or c["state"] == "restarting" else "on" if on else "off",
                     "vram": vram, "ram": container_ram(c["id"]) if on else None,
                     "tip": f"Container {c['name']}\n{c['image']}\n{c['status']}", "level": 0})
        if c["port"] and web.get(c["name"]) is not False:
            rows[-1].update(url=f"http://127.0.0.1:{c['port']}/", web_host=c["name"], web_port=c["port"])
        if not on:
            if "ollama" in c["image"]:
                rows += ollama_disk_rows(c)   # its models still show (from disk) while it's stopped
            continue
        # Working right now? Its programs are using the card or the CPU (Strata says so itself, below).
        sm, cpu = gpu_work.get(c["id"], 0), container_cpu(c["id"])
        work = (f"using the graphics card ({sm:.0f}%)" if sm >= WORK_GPU else
                f"using the CPU ({cpu:.1f} cores)" if cpu is not None and cpu >= WORK_CPU else None)
        rows[-1]["work"] = work
        if "strata" in c["image"] and c["port"] and not c["starting"]:
            st = strata_status(c["port"])
            if st:
                rows[-1]["strata"] = st
                if st["busy"] or st["queued"]:
                    rows[-1]["work"] = f"answering a chat ({st['phase'] or 'working'})" + (
                        f", {st['queued']} more waiting" if st["queued"] else "")
                    rows[-1]["sub"] = (f"busy answering ({st['phase'] or 'working'})"
                                       + (f" · {st['queued']} waiting" if st["queued"] else "") + f" · :{c['port']}")
        if "ollama" in c["image"]:
            try:
                models = ollama_rows(chat, c)
            except (OSError, ValueError, KeyError, TypeError):
                models = []   # still starting up
            for m in models:   # a loaded model is working when its Ollama is
                m["work"] = work if m["state"] == "on" else None
            rows += models
        elif "comfyui" in c["image"] and vram and vram > COMFY_LOADED:
            rows.append({"key": "comfy", "kind": "comfy", "name": "Image models", "sub": "loaded in VRAM",
                         "state": "on", "vram": vram, "ram": None, "level": 1,
                         "tip": "ComfyUI loads models when a workflow runs.\nUNLOAD frees them; the container keeps running."})
    rows += app_rows(gpu_tot[1] - gpu_tot[0] if gpu_tot else None)
    labels, names = read_labels(), read_names()
    for r in rows:
        r["label"] = labels.get(r["key"], "")
        named = names.get(r["key"]) if isinstance(names.get(r["key"]), dict) else {}
        r["title"] = str(named.get("title") or r["name"])
        use = str(named.get("use") or "")
        r["use"] = use if use and use != "none" else None   # the web page to use it on (Open WebUI, its own page)
        r["nolink"] = use == "none"                          # a helper with nothing to use it on
        r["group"] = group_of(r)
    return rows


def start_app(app):
    if app.get("service"):
        run(["systemctl", "--user", "start", app["service"]], timeout=120)
        return
    # Its own transient --user unit, so it outlives whoever pressed START (the hub service, the panel).
    unit = "aimon-" + re.sub(r"[^A-Za-z0-9_.-]", "-", app["key"].split(":", 1)[-1])
    subprocess.run(["systemctl", "--user", "reset-failed", unit + ".service"], capture_output=True, timeout=10)
    run(["systemd-run", "--user", "--collect", "--quiet", "--unit", unit, "--"]
        + list(app.get("start") or [app["exe"]]), timeout=30)
    for _ in range(40):   # wait until it shows (a single-instance program may hand over and quit)
        if _app_pids(app, _procs(), {}):
            return
        time.sleep(0.25)
    raise RuntimeError(f"{app.get('name') or app['exe']} didn't start")


def stop_app(app):
    if app.get("service"):
        run(["systemctl", "--user", "stop", app["service"]], timeout=120)
        return
    pids = _app_pids(app, _procs(), {})
    for sig in (15, 9):
        for p in pids:
            try:
                os.kill(int(p), sig)
            except (ProcessLookupError, PermissionError):
                pass
        for _ in range(40):
            if not _app_pids(app, _procs(), {}):
                return
            time.sleep(0.25)
        pids = _app_pids(app, _procs(), {})
    raise RuntimeError(f"{app.get('name') or app['exe']} didn't stop")


def start_row(row):
    if row["kind"] == "docker":
        run(["docker", "start", row["name"]], timeout=120)
    elif row["kind"] == "app":
        if not row.get("control", True):
            raise ValueError(f"{row['name']} is started and stopped by its own program, not from here")
        start_app(row["app"])
    elif row["kind"] == "ollama":
        if row.get("runner_off"):   # a model of a stopped Ollama: start Ollama first and wait for it
            run(["docker", "start", row["runner_off"]], timeout=120)
            for _ in range(60):
                try:
                    http_json(f"{row['base']}/api/tags")
                    break
                except (OSError, ValueError):
                    time.sleep(1)
        # keep_alive -1 keeps it loaded until STOP. Embedding models can't generate, so they load through embed.
        try:
            http_json(f"{row['base']}/api/generate", {"model": row["model"], "keep_alive": -1}, timeout=600)
        except urllib.error.HTTPError:
            http_json(f"{row['base']}/api/embed", {"model": row["model"], "input": "load", "keep_alive": -1}, timeout=600)


def stop_row(row):
    if row["kind"] == "docker":
        run(["docker", "stop", row["name"]], timeout=120)
    elif row["kind"] == "app":
        if not row.get("control", True):
            raise ValueError(f"{row['name']} is started and stopped by its own program, not from here")
        stop_app(row["app"])
    elif row["kind"] == "ollama":
        http_json(f"{row['base']}/api/generate", {"model": row["model"], "keep_alive": 0}, timeout=60)
    else:
        http_json(f"{COMFY}/interrupt", {}, timeout=10)
        http_json(f"{COMFY}/free", {"unload_models": True, "free_memory": True}, timeout=60)
