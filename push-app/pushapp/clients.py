"""Thin Jellyfin and Syncthing REST clients (stdlib only)."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .engine import Item


def _get(url: str, headers: dict, timeout: float = 60, method: str = "GET"):
    req = urllib.request.Request(url, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return json.loads(body) if body else None


class Jellyfin:
    """Maps a file path to its Jellyfin item. Jellyfin and the push app both see the library
    under /data/media, so paths compare directly. The whole Movie+Episode index is one call;
    it is cached and refetched on a miss (rate-limited), so a just-imported file is found."""

    def __init__(self, url: str, key: str, user: str | None = None, ttl: float = 600, miss_refresh: float = 30):
        self.url, self.key = url.rstrip("/"), key
        self.user, self._uid = user, None  # user name whose watched state the picker shows
        self.ttl, self.miss_refresh = ttl, miss_refresh
        self._index: dict[str, Item] = {}
        self._at = 0.0
        self._lock = threading.Lock()

    def _fetch(self) -> None:
        data = self.get("/Items", Recursive="true", IncludeItemTypes="Movie,Episode",
                        Fields="Path,MediaSources", EnableImages="false", EnableUserData="false")
        idx = {}
        for it in data.get("Items", []):
            p = it.get("Path")
            if not p:
                continue
            if it.get("Type") == "Episode":
                name = f'{it.get("SeriesName")} S{it.get("ParentIndexNumber") or 0:02}E{it.get("IndexNumber") or 0:02}'
            else:
                name = it.get("Name") or p.rsplit("/", 1)[-1]
            item = Item(it["Id"], name, it.get("Type", "Movie"), it.get("SeriesId"), it.get("SeasonId"))
            # Multi-version films: Jellyfin reports one item with several MediaSources, and Path is
            # only the primary file. Index every source path so the 1080p tier maps to the same item
            # (else it lands in the manifest as "unknown" and Moonfin cannot show it — 2026-12-07).
            paths = {p}
            paths.update(s.get("Path") for s in it.get("MediaSources") or [] if s.get("Path"))
            for path in paths:
                idx[path] = item
        self._index, self._at = idx, time.monotonic()

    @property
    def _h(self) -> dict:
        return {"Authorization": f'MediaBrowser Token="{self.key}"'}

    def get(self, path: str, **q):
        qs = urllib.parse.urlencode({k: v for k, v in q.items() if v is not None})
        return _get(f"{self.url}{path}?{qs}", self._h)

    def uid(self) -> str:
        if self._uid is None:
            users = self.get("/Users")
            pick = [u for u in users if u["Name"] == self.user] or \
                   [u for u in users if u.get("Policy", {}).get("IsAdministrator")] or users
            self._uid = pick[0]["Id"]
        return self._uid

    def search(self, term: str) -> list[dict]:
        return self.get(f"/Users/{self.uid()}/Items", searchTerm=term, IncludeItemTypes="Movie,Series",
                        Recursive="true", Limit=40, Fields="Path,ProductionYear,ChildCount",
                        EnableImages="false").get("Items", [])

    def item(self, item_id: str) -> dict:
        return self.get(f"/Users/{self.uid()}/Items/{item_id}", Fields="Path,MediaSources,ProductionYear")

    def episodes(self, series_id: str) -> list[dict]:
        return self.get(f"/Shows/{series_id}/Episodes", UserId=self.uid(), Fields="Path,MediaSources",
                        EnableImages="false").get("Items", [])

    def image(self, item_id: str, width: int) -> tuple[bytes, str]:
        q = urllib.parse.urlencode({"maxWidth": width, "quality": 85})
        req = urllib.request.Request(f"{self.url}/Items/{item_id}/Images/Primary?{q}", headers=self._h)
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(), r.headers.get("Content-Type", "image/jpeg")

    def item_for(self, path: str) -> Item | None:
        with self._lock:
            age = time.monotonic() - self._at
            if not self._index or age > self.ttl:
                self._fetch()
            elif path not in self._index and age > self.miss_refresh:
                self._fetch()
            return self._index.get(path)

    def paths(self) -> list[str]:
        """Every library path Jellyfin knows (all MediaSources of multi-version films included)."""
        with self._lock:
            if not self._index or time.monotonic() - self._at > self.ttl:
                self._fetch()
            return list(self._index)


class HomeAssistant:
    """Free space per device from the HA companion app's storage sensor (PUSH_PLAN B1/B2)."""

    def __init__(self, url: str, token: str):
        self.url, self.h = url.rstrip("/"), {"Authorization": f"Bearer {token}"}

    def free(self, sensor: str) -> tuple[int | None, float | None]:
        """(free bytes, unix time of the reading). The companion app's storage sensor reports % free as
        state and e.g. "Free internal storage": "127GB" (whole GB, no space; seen 2026-12-06 on the tab).
        A plain GB state is accepted too."""
        import re
        from datetime import datetime
        s = _get(f"{self.url}/api/states/{sensor}", self.h, timeout=10)
        attrs = s.get("attributes") or {}
        mults = {"KB": 1024, "MB": 1024**2, "MIB": 1024**2, "GB": 1024**3, "GIB": 1024**3, "TB": 1024**4}
        text = attrs.get("Free internal storage")
        if text is None and str(attrs.get("unit_of_measurement", "")).upper() in mults:
            text = f'{s.get("state")}{attrs["unit_of_measurement"]}'
        m = re.fullmatch(r"\s*([\d.]+)\s*([A-Za-z]+)\s*", str(text or ""))
        if not m or m.group(2).upper() not in mults:
            return None, None
        val, mult = float(m.group(1)), mults[m.group(2).upper()]
        # last_updated only moves when the value changes; last_reported (HA ≥ 2024.3) on every report
        ts = s.get("last_reported") or s["last_updated"]
        at = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        return int(val * mult), at


class Syncthing:
    def __init__(self, url: str, key: str):
        self.url, self.h = url.rstrip("/"), {"X-API-Key": key}

    def scan(self, folder: str, subs: list[str]) -> None:
        q = [("folder", folder)] + [("sub", s) for s in subs]
        _get(f"{self.url}/rest/db/scan?{urllib.parse.urlencode(q)}", self.h, timeout=10, method="POST")

    def connections(self) -> dict:
        return _get(f"{self.url}/rest/system/connections", self.h, timeout=10).get("connections", {})

    def device_stats(self) -> dict:
        return _get(f"{self.url}/rest/stats/device", self.h, timeout=10)

    def remote_need(self, folder: str, device_id: str) -> list[dict]:
        """Files the device still needs (name, size, deleted)."""
        q = urllib.parse.urlencode({"folder": folder, "device": device_id, "perpage": 100000})
        return _get(f"{self.url}/rest/db/remoteneed?{q}", self.h, timeout=20).get("files", [])

    def local_names(self, folder: str, prefix: str = "") -> set[str]:
        """Paths the NAS has already scanned into its index (a fresh hardlink isn't, for ~65 s/5 GB)."""
        q = urllib.parse.urlencode({"folder": folder, "prefix": prefix} if prefix else {"folder": folder})
        tree = _get(f"{self.url}/rest/db/browse?{q}", self.h, timeout=20) or []
        out: set[str] = set()

        def walk(nodes, base):
            for n in nodes:
                p = f"{base}{n['name']}"
                if n.get("type") == "FILE_INFO_TYPE_DIRECTORY":
                    walk(n.get("children") or [], p + "/")
                else:
                    out.add(p)
        walk(tree, f"{prefix}/" if prefix else "")
        return out

    def has_file(self, folder: str, name: str) -> bool:
        """Is this path in the NAS index yet? (404 until the scan has reached it)"""
        q = urllib.parse.urlencode({"folder": folder, "file": name})
        try:
            _get(f"{self.url}/rest/db/file?{q}", self.h, timeout=10)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            raise

    def need_bytes(self, folder: str, device_id: str) -> int:
        """Bytes Syncthing still has to send this device: the `pending` term of the fit rule."""
        q = urllib.parse.urlencode({"folder": folder, "device": device_id})
        return int(_get(f"{self.url}/rest/db/completion?{q}", self.h, timeout=10).get("needBytes", 0))
