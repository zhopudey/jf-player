"""Thin Jellyfin and Syncthing REST clients (stdlib only)."""
from __future__ import annotations

import json
import threading
import time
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

    def __init__(self, url: str, key: str, ttl: float = 600, miss_refresh: float = 30):
        self.url, self.key = url.rstrip("/"), key
        self.ttl, self.miss_refresh = ttl, miss_refresh
        self._index: dict[str, Item] = {}
        self._at = 0.0
        self._lock = threading.Lock()

    def _fetch(self) -> None:
        q = urllib.parse.urlencode({"Recursive": "true", "IncludeItemTypes": "Movie,Episode",
                                    "Fields": "Path", "EnableImages": "false", "EnableUserData": "false"})
        data = _get(f"{self.url}/Items?{q}", {"Authorization": f'MediaBrowser Token="{self.key}"'})
        idx = {}
        for it in data.get("Items", []):
            p = it.get("Path")
            if not p:
                continue
            if it.get("Type") == "Episode":
                name = f'{it.get("SeriesName")} S{it.get("ParentIndexNumber") or 0:02}E{it.get("IndexNumber") or 0:02}'
            else:
                name = it.get("Name") or p.rsplit("/", 1)[-1]
            idx[p] = Item(it["Id"], name)
        self._index, self._at = idx, time.monotonic()

    def item_for(self, path: str) -> Item | None:
        with self._lock:
            age = time.monotonic() - self._at
            if not self._index or age > self.ttl:
                self._fetch()
            elif path not in self._index and age > self.miss_refresh:
                self._fetch()
            return self._index.get(path)


class Syncthing:
    def __init__(self, url: str, key: str):
        self.url, self.h = url.rstrip("/"), {"X-API-Key": key}

    def scan(self, folder: str, subs: list[str]) -> None:
        q = [("folder", folder)] + [("sub", s) for s in subs]
        _get(f"{self.url}/rest/db/scan?{urllib.parse.urlencode(q)}", self.h, timeout=10, method="POST")

    def need_bytes(self, folder: str, device_id: str) -> int:
        """Bytes Syncthing still has to send this device: the `pending` term of the fit rule."""
        q = urllib.parse.urlencode({"folder": folder, "device": device_id})
        return int(_get(f"{self.url}/rest/db/completion?{q}", self.h, timeout=10).get("needBytes", 0))
