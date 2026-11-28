# AI Hub and AI Model Monitor

The AI Model Monitor panel and the AI Hub web page: what's loaded or busy on each of Andrew's PCs, with START / STOP, and a Home page of tiles that open every program and project, on the PC or on the phone over Tailscale.

## Language

### PCs and hubs

**Main PC**:
Andrew's desktop with the big graphics card (192.168.50.242); runs the card keeper and most desktop apps.
_Avoid_: desktop, workstation

**Server**:
The always-on PC (192.168.50.235) that runs the main hub, Open WebUI, TTR and the docs.
_Avoid_: NAS, box

**Hub**:
One PC's copy of `aihub.py` on port 8090; each PC runs its own and adds the other PCs' readings from their hubs.
_Avoid_: dashboard, monitor (when meaning the web page)

**Docs hub**:
The hub that keeps the docs, checklists and `projects.json` (the server's); other hubs pass those requests on to it.

**Card keeper**:
The one referee for a graphics card that holds one big AI model at a time (`card.py`).
_Avoid_: GPU scheduler

### The Home page

**Tile**:
One program or project on the Home page, from `projects.json`; a click opens its first place.
_Avoid_: card, project card, shortcut

**Place**:
Somewhere a tile opens: a web link, a shared folder, a program started on a PC's screen, or a folder in VS Code / Files.

**Launcher**:
A program a PC's own config lets the hub start (`launchers` in `~/.config/aihub/config.json`); the page can only pick from them.

**Everyday**:
The pinned tiles at the top of Home.

**Area**:
A coloured block of top groups on Home (TTR, Chook Nation, AI).

### Remote access

**Remote link**:
A tile's private Tailscale https address, used instead of its `127.0.0.1` link when the hub is opened from another device.
_Avoid_: public link, Funnel

**Serve**:
One `tailscale serve` address for one app, on the PC it runs on, on its own https port (never the app's own port).

**Viewer**:
The PC the browser is on, as the hub works it out; none means another device (the phone).

**PC only**:
A tile whose web page only opens on the PC itself, because it has no remote link.
_Avoid_: dead link, offline

**Never remote**:
Apps kept on the PC only because of private money data (Money Trail, Discrepancy Finder and the like); they never get a remote link.
_Avoid_: blocked, hidden

**Door**:
An app's own password-protected way in from Tailscale (Coding Console's https://cc.testtagrepair.co.nz), used instead of a new open address. In the File access tab, a door is instead a folder shown inside a container (`aidoor.py`).
