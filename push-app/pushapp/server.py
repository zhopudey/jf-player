"""Push app HTTP API (PUSH_PLAN C2). Stdlib only; LAN port, CF Access in front later (C6).

GET  /api/devices                  name, connected, last seen, free + age, reserve, pending, on-device total, rate, stall
PUT  /api/devices/<name> {reserve_gb}
POST /api/check  {paths[]}         per device: size to add, fits, how many already on it
POST /api/send   {device, paths[]}
POST /api/remove {device, paths[]}
GET  /api/items?device=            what's in the device folder: preparing → syncing (x %) → on device
Paths may be files or folders (a film folder, a season, a series), as /data/media/…, /mnt/user/data/media/…
or library-relative. Every error is {"error": "<one line>"}.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.parse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .clients import HomeAssistant, Jellyfin, Syncthing
from .engine import GB, VIDEO, Engine, PushError, fits

STALL_S = 300      # connected, bytes owed, nothing moved for 5 min
SAMPLE_S = 10
FREE_STALE_S = 6 * 3600


class App:
    def __init__(self, cfg: dict, state_path: str):
        self.cfg = cfg
        self.state_path = state_path
        self.st = Syncthing(**cfg["syncthing"])
        self.ha = HomeAssistant(**cfg["ha"]) if cfg.get("ha") else None
        self.devices = cfg["devices"]
        self.eng = Engine(cfg.get("data", "/data"), Jellyfin(**cfg["jellyfin"]), self.st, self.devices,
                          lock_dir=os.path.dirname(state_path))
        self.state = self._load_state()
        # per device: deque[(t, needBytes)], plus last time needBytes went down
        self.samples = {d: deque(maxlen=60) for d in self.devices}
        self.moved_at = {d: time.time() for d in self.devices}
        self.conn: dict = {}
        self.lock = threading.Lock()
        self.removed_names: dict[str, str] = {}  # rel → title, so "removing…" rows keep their name

    # ---- settings that the Devices page can change -----------------------------------------
    def _load_state(self) -> dict:
        try:
            with open(self.state_path) as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def reserve(self, dev: str) -> int:
        gb = self.state.get("reserve_gb", {}).get(dev, self.devices[dev].get("reserve_gb", 10))
        return int(gb * GB)

    def set_reserve(self, dev: str, gb: float) -> None:
        if dev not in self.devices:
            raise PushError(f"unknown device '{dev}'")
        if not 0 <= gb <= 500:
            raise PushError("reserve must be 0–500 GB")
        self.state.setdefault("reserve_gb", {})[dev] = gb
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    # ---- background sampler: connection state and transfer rate ---------------------------
    def sample_forever(self) -> None:
        while True:
            try:
                self.sample()
            except Exception as e:  # Syncthing restarting etc.; keep the last good state
                print(f"sample failed: {e}", file=sys.stderr)
            time.sleep(SAMPLE_S)

    def sample(self) -> None:
        conn = self.st.connections()
        stats = self.st.device_stats()
        now = time.time()
        with self.lock:
            for dev, d in self.devices.items():
                c = conn.get(d["id"], {})
                self.conn[dev] = {"connected": bool(c.get("connected")),
                                  "last_seen": (stats.get(d["id"]) or {}).get("lastSeen")}
                need = self.st.need_bytes(d["folder"], d["id"])
                s = self.samples[dev]
                if s and need < s[-1][1]:
                    self.moved_at[dev] = now
                if not s or need > s[-1][1]:  # new work queued: the stall clock starts now
                    self.moved_at[dev] = now
                s.append((now, need))

    def rate(self, dev: str) -> float:
        """Bytes/s over the last 30 s; 0 once nothing is owed."""
        s = [x for x in self.samples[dev] if x[0] >= time.time() - 35]
        if len(s) < 2 or s[-1][1] == 0:
            return 0.0
        done = sum(max(0, a[1] - b[1]) for a, b in zip(s, s[1:]))
        return done / max(1.0, s[-1][0] - s[0][0])

    # ---- endpoints ------------------------------------------------------------------------
    def free(self, dev: str) -> tuple[int | None, float | None]:
        sensor = self.devices[dev].get("free_sensor")
        if not (self.ha and sensor):
            return None, None
        try:
            return self.ha.free(sensor)
        except Exception:
            return None, None

    def device_info(self, dev: str) -> dict:
        d = self.devices[dev]
        pending = self.st.need_bytes(d["folder"], d["id"])
        free, at = self.free(dev)
        age = None if at is None else int(time.time() - at)
        stale = age is not None and age > FREE_STALE_S
        items = self.eng.read_manifest(dev).get("items", [])
        need = {f["name"] for f in self.st.remote_need(d["folder"], d["id"])}
        with self.lock:
            c = dict(self.conn.get(dev, {}))
            moved = self.moved_at[dev]
        rate = self.rate(dev)
        stalled = bool(c.get("connected")) and pending > 0 and time.time() - moved > STALL_S
        return {
            "name": dev,
            "label": d.get("label", dev),
            "connected": c.get("connected"),
            "last_seen": c.get("last_seen"),
            "free": None if stale else free,
            "free_age_s": age,
            "free_note": ("free space unknown (HA app not set up)" if free is None and age is None
                          else f"free space unknown since {age // 3600} h" if stale else None),
            "reserve": self.reserve(dev),
            "pending": pending,
            "on_device": sum(i.get("size", 0) for i in items if i["path"] not in need),
            "titles": sum(1 for i in items if i["path"] not in need),
            "rate": int(rate),
            "eta_s": int(pending / rate) if rate > 0 and pending else None,
            "stalled": stalled,
        }

    def devices_info(self) -> list[dict]:
        return [self.device_info(dev) for dev in self.devices]

    def check(self, paths: list[str]) -> dict:
        rels = self.eng.expand(paths)
        if not rels:
            raise PushError("no video files in that selection")
        items = []
        for rel in rels:
            it = self.eng.jf.item_for(os.path.join(self.eng.media, rel))
            items.append({"path": rel, "name": it.name if it else os.path.basename(rel),
                          "known": it is not None, "size": self.eng.size_of(rel)})
        total = sum(i["size"] for i in items)
        out = []
        for dev, d in self.devices.items():
            have = [i for i in items if self.eng.on_device(dev, i["path"])]
            add = total - sum(i["size"] for i in have)
            free, at = self.free(dev)
            stale = at is not None and time.time() - at > FREE_STALE_S
            pending = self.st.need_bytes(d["folder"], d["id"])
            ok = None if free is None or stale else fits(free, pending, add, self.reserve(dev))
            out.append({"device": dev, "label": d.get("label", dev), "size": add, "total": total,
                        "on_device": len(have), "of": len(items), "fits": ok,
                        "free": None if stale else free, "free_age_s": None if at is None else int(time.time() - at),
                        "pending": pending, "reserve": self.reserve(dev)})
        return {"items": items, "devices": out}

    def items(self, dev: str) -> list[dict]:
        d = self.devices.get(dev)
        if d is None:
            raise PushError(f"unknown device '{dev}'")
        manifest = {i["path"]: i for i in self.eng.read_manifest(dev).get("items", [])}
        need_all = {f["name"]: f for f in self.st.remote_need(d["folder"], d["id"])}
        need = {k: f for k, f in need_all.items() if not f.get("deleted")}
        pending = self.st.need_bytes(d["folder"], d["id"])
        rels = self.eng.pushed(dev)
        try:
            scanned = self.st.local_names(d["folder"])
        except Exception:
            # Syncthing 2.1.7's browse returns 500 while a new folder is mid-scan; ask per file instead
            scanned = {r for r in rels if r in need or self.st.has_file(d["folder"], r)}
        needed = [r for r in rels if r in need]
        out = []
        for rel in rels:
            m = manifest.get(rel, {})
            size = os.path.getsize(os.path.join(self.eng.device_dir(dev), rel))
            row = {"path": rel, "name": m.get("name", os.path.basename(rel)), "itemId": m.get("itemId"),
                   "size": size}
            if rel not in scanned:
                row["state"] = "preparing"       # NAS still hashing the new link
            elif rel in need:
                row["state"] = "syncing"
                # Syncthing only says how much the device still needs overall; per title that is exact
                # only when one title is in flight.
                if len(needed) == 1:
                    row["pct"] = max(0, min(100, round(100 * (1 - pending / max(1, size)))))
            else:
                row["state"] = "on device"
            out.append(row)
        # Unlinked here but not yet deleted on the device (it may be asleep or offline).
        for name, f in need_all.items():
            if f.get("deleted") and name.lower().endswith(VIDEO) and name not in rels:
                out.append({"path": name, "name": self.removed_names.get(name, os.path.basename(name)),
                            "itemId": None, "size": 0, "state": "removing"})
        return out

    def note_removed(self, dev: str, rels: list[str]) -> None:
        names = {i["path"]: i.get("name") for i in self.eng.read_manifest(dev).get("items", [])}
        for r in rels:
            if names.get(r):
                self.removed_names[r] = names[r]


class Handler(BaseHTTPRequestHandler):
    app: App = None  # set in serve()
    server_version = "push/1"

    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def _send(self, code: int, body) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _static(self, name: str, ctype: str) -> None:
        with open(os.path.join(os.path.dirname(__file__), "static", name), "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            raise PushError("body is not JSON")
        if not isinstance(b, dict):
            raise PushError("body must be a JSON object")
        return b

    @staticmethod
    def _paths(b: dict) -> list[str]:
        p = b.get("paths")
        if not isinstance(p, list) or not p or not all(isinstance(x, str) for x in p):
            raise PushError("give paths: a non-empty list of strings")
        # Cinephage-side host paths work too
        return [re.sub(r"^/mnt/user/data/", "/data/", x) for x in p]

    def _dispatch(self, method: str) -> None:
        url = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        a, path = self.app, url.path.rstrip("/") or "/"
        try:
            if method == "GET" and path == "/":
                return self._static("index.html", "text/html; charset=utf-8")
            if method == "GET" and path == "/api/health":
                return self._send(200, {"ok": True})
            if method == "GET" and path == "/api/devices":
                return self._send(200, a.devices_info())
            if method == "PUT" and path.startswith("/api/devices/"):
                b = self._body()
                try:
                    gb = float(b.get("reserve_gb"))
                except (TypeError, ValueError):
                    raise PushError("reserve_gb must be a number")
                a.set_reserve(path.rsplit("/", 1)[1], gb)
                return self._send(200, a.device_info(path.rsplit("/", 1)[1]))
            if method == "GET" and path == "/api/items":
                return self._send(200, a.items(q.get("device", "")))
            if method == "POST" and path == "/api/check":
                return self._send(200, a.check(self._paths(self._body())))
            if method == "POST" and path in ("/api/send", "/api/remove"):
                b = self._body()
                dev = b.get("device")
                a.eng.device_dir(dev if isinstance(dev, str) else "")
                if path == "/api/send":
                    rels = a.eng.expand(self._paths(b))
                    res = a.eng.send(dev, rels)
                else:
                    rels = a.eng.expand(self._paths(b), device=dev)
                    a.note_removed(dev, rels)
                    res = a.eng.remove(dev, rels)
                return self._send(200, {"results": [r.__dict__ for r in res],
                                        "unknown": getattr(a.eng, "unknown", [])})
            return self._send(404, {"error": f"no such endpoint: {method} {path}"})
        except PushError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            return self._send(500, {"error": msg[:160]})

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")


def serve(config_path: str, port: int) -> None:
    with open(config_path) as f:
        cfg = json.load(f)
    app = App(cfg, os.path.join(os.path.dirname(config_path), "state.json"))
    Handler.app = app
    threading.Thread(target=app.sample_forever, daemon=True).start()
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"push API on :{port}", file=sys.stderr)
    httpd.serve_forever()


if __name__ == "__main__":
    serve(os.environ.get("PUSH_CONFIG", "/config/config.json"), int(os.environ.get("PUSH_PORT", "8097")))
