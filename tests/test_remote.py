"""Remote access to apps (ticket remote-access-to-apps/01): the table, the never-remote rule, which PC a browser
is on, the serve plan, and the page's choice between a tile's local and remote link.
Run: python3 -m unittest tests.test_remote   (the page check needs node; it never calls tailscale)"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import remote  # noqa: E402

TABLE = {
    "pcs": {"Main PC": "main.example.ts.net", "Server": "server.example.ts.net"},
    "never_remote": [{"id": "money-trail", "port": 8805, "why": "money"},
                     {"id": "discrepancy-finder", "port": 8825, "why": "money"}],
    "apps": [{"id": "sushi-rain", "pc": "Main PC", "port": 8777, "https": 18777},
             {"id": "tak-sound", "pc": "Main PC", "port": 8830, "https": 18830},
             {"id": "server-thing", "pc": "Server", "port": 8000, "https": 18000}],
    "doors": {"coding-console": "https://cc.example.co.nz/"},
}


def web(url):
    return {"kind": "web", "label": "x", "url": url}


def tile(pid, *urls, pc="Main PC", **extra):
    return {"id": pid, "name": pid, "places": [web(u) for u in urls] + [{"kind": "run", "run": pid, "pc": pc}], **extra}


class TableRules(unittest.TestCase):
    def test_repo_table_is_valid(self):
        t = remote.load_table()
        remote.check_table(t)   # raises if wrong
        never = {x.get("port") for x in t["never_remote"]}
        self.assertTrue({8805, 8825} <= never, "Money Trail and Discrepancy Finder are never remote")
        self.assertIn("coding-console", t["doors"])
        self.assertTrue(t["doors"]["coding-console"].startswith("https://"))

    def test_never_remote_app_in_table_is_refused(self):
        bad = dict(TABLE, apps=TABLE["apps"] + [{"id": "money-trail", "pc": "Main PC", "port": 8805, "https": 18805}])
        with self.assertRaisesRegex(ValueError, "never"):
            remote.check_table(bad)

    def test_never_remote_port_under_another_name_is_refused(self):
        bad = dict(TABLE, apps=TABLE["apps"] + [{"id": "renamed", "pc": "Main PC", "port": 8825, "https": 18825}])
        with self.assertRaisesRegex(ValueError, "never"):
            remote.check_table(bad)

    def test_https_port_same_as_app_port_is_refused(self):
        bad = dict(TABLE, apps=[{"id": "a", "pc": "Main PC", "port": 8777, "https": 8777}])
        with self.assertRaisesRegex(ValueError, "own"):
            remote.check_table(bad)

    def test_two_apps_on_one_https_port_is_refused(self):
        bad = dict(TABLE, apps=[{"id": "a", "pc": "Main PC", "port": 1, "https": 18000},
                                {"id": "b", "pc": "Main PC", "port": 2, "https": 18000}])
        with self.assertRaisesRegex(ValueError, "18000"):
            remote.check_table(bad)

    def test_unknown_pc_is_refused(self):
        bad = dict(TABLE, apps=[{"id": "a", "pc": "Laptop", "port": 1, "https": 18001}])
        with self.assertRaisesRegex(ValueError, "Laptop"):
            remote.check_table(bad)


class RemoteLink(unittest.TestCase):
    def test_table_app_gets_its_https_address(self):
        self.assertEqual(remote.link(tile("sushi-rain", "http://127.0.0.1:8777"), TABLE),
                         "https://main.example.ts.net:18777")

    def test_door_wins_for_coding_console(self):
        self.assertEqual(remote.link(tile("coding-console", "http://127.0.0.1:8842/"), TABLE), "https://cc.example.co.nz/")

    def test_hand_set_remote_is_used(self):
        p = tile("other", "http://127.0.0.1:9999", remote="https://main.example.ts.net:19999")
        self.assertEqual(remote.link(p, TABLE), "https://main.example.ts.net:19999")

    def test_hand_set_remote_must_be_https(self):
        self.assertIsNone(remote.link(tile("other", "http://127.0.0.1:9999", remote="http://x:1"), TABLE))

    def test_never_remote_by_id_gets_nothing_even_if_set_by_hand(self):
        p = tile("money-trail", "http://127.0.0.1:8805/", remote="https://main.example.ts.net:18805")
        self.assertIsNone(remote.link(p, TABLE))

    def test_never_remote_by_port_gets_nothing(self):
        p = tile("renamed-money", "http://127.0.0.1:8825/", remote="https://main.example.ts.net:18825")
        self.assertIsNone(remote.link(p, TABLE))
        self.assertTrue(remote.never(p, TABLE))

    def test_never_remote_port_on_a_lan_link_gets_nothing(self):
        p = {"id": "other-money", "places": [web("http://192.168.50.242:8805/")], "remote": "https://x.ts.net:1"}
        self.assertIsNone(remote.link(p, TABLE))

    def test_tile_without_one_gets_nothing(self):
        self.assertIsNone(remote.link(tile("plain", "http://127.0.0.1:4100/"), TABLE))

    def test_annotate_sets_remote_and_pc_and_strips_never(self):
        items = [tile("sushi-rain", "http://127.0.0.1:8777"),
                 tile("money-trail", "http://127.0.0.1:8805/", remote="https://x.ts.net:1"),
                 tile("server-thing", "http://127.0.0.1:8000", pc="Server"),
                 {"id": "box", "name": "box", "places": [], "container": {"pc": "Server", "key": "docker:x"}}]
        out = remote.annotate(items, TABLE)
        self.assertEqual(out[0]["remote"], "https://main.example.ts.net:18777")
        self.assertEqual(out[0]["remote_pc"], "Main PC")
        self.assertEqual(out[0]["remote_port"], 8777)
        self.assertNotIn("remote", out[1])
        self.assertTrue(out[1]["never_remote"])
        self.assertEqual(out[1]["remote_pc"], "Main PC")
        self.assertEqual(out[2]["remote"], "https://server.example.ts.net:18000")
        self.assertEqual(out[3]["remote_pc"], "Server")
        self.assertIn("remote", items[1], "the saved list itself isn't changed")

    def test_annotate_without_a_table_gives_no_remote_links(self):
        out = remote.annotate([tile("other", "http://127.0.0.1:9999", remote="https://x.ts.net:19999")], None)
        self.assertNotIn("remote", out[0])


class Viewer(unittest.TestCase):
    CFG = {"name": "Server", "lan_ip": "192.168.50.235",
           "peers": [{"name": "Main PC", "url": "http://192.168.50.242:8090"}]}

    def v(self, ip, headers=None):
        return remote.viewer(ip, headers or {}, self.CFG)

    def test_loopback_is_this_pc(self):
        self.assertEqual(self.v("127.0.0.1"), "Server")
        self.assertEqual(self.v("::1"), "Server")

    def test_own_lan_address_is_this_pc(self):
        self.assertEqual(self.v("192.168.50.235"), "Server")
        self.assertEqual(self.v("::ffff:192.168.50.235"), "Server")

    def test_peer_address_is_that_pc(self):
        self.assertEqual(self.v("192.168.50.242"), "Main PC")

    def test_phone_on_home_wifi_is_another_device(self):
        self.assertIsNone(self.v("192.168.50.77"))

    def test_tailscale_address_is_another_device(self):
        self.assertIsNone(self.v("100.101.102.103"))

    def test_through_a_proxy_is_another_device(self):
        # tailscale serve (and Caddy) connect from the PC itself, but say who asked
        for h in ({"X-Forwarded-For": "100.1.2.3"}, {"Tailscale-User-Login": "a@b"}, {"Forwarded": "for=1.2.3.4"},
                  {"X-Real-IP": "1.2.3.4"}, {"CF-Connecting-IP": "1.2.3.4"}):
            self.assertIsNone(self.v("192.168.50.235", h), h)
            self.assertIsNone(self.v("127.0.0.1", h), h)


STATUS = {"TCP": {"8443": {"HTTPS": True}, "18830": {"HTTPS": True}, "18777": {"HTTPS": True}},
          "Web": {"main.example.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://192.168.50.242:8448"}}},
                  "main.example.ts.net:18777": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8777"}}},
                  "main.example.ts.net:18830": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9999"}}}}}


class ServePlan(unittest.TestCase):
    def test_plan_for_one_pc(self):
        rows = {r["id"]: r for r in remote.plan(TABLE, "Main PC", STATUS)}
        self.assertEqual(set(rows), {"sushi-rain", "tak-sound"}, "only this PC's apps")
        self.assertEqual(rows["sushi-rain"]["do"], "already")
        self.assertIsNone(rows["sushi-rain"]["cmd"])
        self.assertEqual(rows["tak-sound"]["do"], "taken", "a port serving something else is left alone")
        self.assertIsNone(rows["tak-sound"]["cmd"])

    def test_new_serve_has_its_own_port(self):
        rows = remote.plan(TABLE, "Main PC", {})
        r = next(x for x in rows if x["id"] == "sushi-rain")
        self.assertEqual(r["do"], "add")
        self.assertEqual(r["cmd"], ["tailscale", "serve", "--bg", "--https=18777", "http://127.0.0.1:8777"])
        self.assertEqual(r["remote"], "https://main.example.ts.net:18777")

    def test_never_removes_anything(self):
        for r in remote.plan(TABLE, "Main PC", STATUS):
            self.assertNotIn("off", r["cmd"] or [])
            self.assertNotIn("reset", r["cmd"] or [])

    def test_unknown_pc_plans_nothing(self):
        with self.assertRaisesRegex(ValueError, "Laptop"):
            remote.plan(TABLE, "Laptop", {})

    def test_plan_refuses_a_bad_table(self):
        bad = dict(TABLE, apps=[{"id": "money-trail", "pc": "Main PC", "port": 8805, "https": 18805}])
        with self.assertRaisesRegex(ValueError, "never"):
            remote.plan(bad, "Main PC", {})

    def test_command_line_plan(self):
        # what golive-remote.sh runs: tab-separated rows on stdout, from a status file
        with tempfile.TemporaryDirectory() as d:
            status, table = os.path.join(d, "status.json"), os.path.join(d, "table.json")
            with open(status, "w") as f:
                json.dump(STATUS, f)
            with open(table, "w") as f:
                json.dump(TABLE, f)
            r = subprocess.run([sys.executable, os.path.join(HERE, "..", "remote.py"), "plan", "Main PC", status,
                                "--table", table], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [l.split("\t") for l in r.stdout.splitlines()]
            self.assertIn(["tak-sound", "taken", "http://127.0.0.1:8830", "https://main.example.ts.net:18830", ""], lines)


NODE = shutil.which("node")


@unittest.skipUnless(NODE, "needs node")
class PageChoice(unittest.TestCase):
    """The page's pjWebLink, taken out of web/index.html and run in node."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "..", "web", "index.html"), encoding="utf-8") as f:
            src = f.read()
        m = re.search(r"/\* remote-link: begin \*/(.*?)/\* remote-link: end \*/", src, re.S)
        assert m, "pjWebLink markers missing in web/index.html"
        cls.js = m.group(1)

    def choose(self, url, p, viewer, page_host="server.example.ts.net"):
        prog = self.js + f"\nprocess.stdout.write(JSON.stringify(pjWebLink({json.dumps(url)}, {json.dumps(p)}, " \
                         f"{json.dumps(viewer)}, {json.dumps(page_host)})));"
        r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    P = {"id": "sushi-rain", "remote": "https://main.example.ts.net:18777", "remote_pc": "Main PC"}

    def test_on_the_pc_itself_uses_the_local_link(self):
        o = self.choose("http://127.0.0.1:8777/game?x=1#a", self.P, "Main PC", "127.0.0.1")
        self.assertEqual(o["href"], "http://127.0.0.1:8777/game?x=1#a")
        self.assertFalse(o.get("off"))

    def test_from_another_device_uses_the_remote_link_keeping_the_path(self):
        o = self.choose("http://127.0.0.1:8777/game?x=1#a", self.P, None)
        self.assertEqual(o["href"], "https://main.example.ts.net:18777/game?x=1#a")

    def test_from_the_other_pc_uses_the_remote_link(self):
        self.assertEqual(self.choose("http://127.0.0.1:8777/", self.P, "Server")["href"],
                         "https://main.example.ts.net:18777/")

    def test_door_with_a_path_keeps_the_local_path(self):
        p = {"id": "coding-console", "remote": "https://cc.example.co.nz/", "remote_pc": "Main PC"}
        self.assertEqual(self.choose("http://127.0.0.1:8842/", p, None)["href"], "https://cc.example.co.nz/")

    def test_a_second_local_app_on_the_tile_is_pc_only(self):
        p = dict(self.P, remote_port=8777)
        self.assertEqual(self.choose("http://127.0.0.1:8777/", p, None)["href"], "https://main.example.ts.net:18777/")
        o = self.choose("http://127.0.0.1:9000/", p, None)
        self.assertIsNone(o["href"])
        self.assertTrue(o["pcOnly"])

    def test_no_remote_link_says_pc_only(self):
        o = self.choose("http://127.0.0.1:8805/", {"id": "money-trail", "remote_pc": "Main PC", "never_remote": True}, None)
        self.assertIsNone(o["href"])
        self.assertTrue(o["pcOnly"])
        self.assertIn("Main PC", o["off"])

    def test_no_pc_known_and_page_on_localhost_is_local(self):
        o = self.choose("http://127.0.0.1:4100/", {"id": "x"}, None, "localhost")
        self.assertEqual(o["href"], "http://127.0.0.1:4100/")

    def test_no_pc_known_from_phone_is_pc_only(self):
        o = self.choose("http://localhost:4100/", {"id": "x"}, None)
        self.assertIsNone(o["href"])
        self.assertTrue(o["pcOnly"])

    def test_other_addresses_are_left_alone(self):
        for url in ("https://ttr.testtagrepair.co.nz", "http://192.168.50.235:8766", "http://server.example.ts.net:8790/"):
            o = self.choose(url, self.P, None)
            self.assertEqual(o["href"], url)
            self.assertFalse(o.get("off"))


if __name__ == "__main__":
    unittest.main()
