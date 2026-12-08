"""Push engine (PUSH_PLAN C1): hardlink titles into a device's Syncthing folder and out again.

Layout: the push folder mirrors the media library. A library file
    <data>/media/<rel>
is pushed to a device as the hardlink
    <data>/push/<device>/<rel>
so it takes no extra NAS space. That mirror also lets the app map a pushed file back to its
library path (and so to its Jellyfin item) without keeping any other state.
External subtitle files next to the video go with it.

Android cannot create a path containing `: * ? " < > |`, so each path component is cleaned on the
way to the device (`Dhurandhar: The Revenge` → `Dhurandhar - The Revenge`) — the 2026-12-08 blocker:
a colon title sat at 0 % on both devices while a plain probe file arrived in under a minute.
`dev_rel` is the only place that translation happens; `lib_rel` maps back for Jellyfin.

The device folder's `.jfpush.json` is the manifest Moonfin reads (see push_folder_service.dart):
    {"version": 1, "items": [{"path": rel, "itemId": id, "size": bytes, "name": label}]}
It is rebuilt from the folder contents after every change, so it can't drift from what is there.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".webm")
SUBS = (".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup")
MANIFEST = ".jfpush.json"
# Syncthing ignores its own temp-file pattern, so a half-written manifest is never synced.
MANIFEST_TMP = ".syncthing.jfpush.json.tmp"
GB = 1024**3
ILLEGAL = ':*?"<>|'
DEV_TTL = 600  # seconds a device-name → library-path map is reused


def clean_name(name: str) -> str:
    """One path component as the device can create it. A colon becomes the arrs' ` - `."""
    for ch in ILLEGAL:
        name = name.replace(ch, " - " if ch == ":" else "-")
    return re.sub(r"\s{2,}", " ", name).strip().rstrip(".") or "_"


class PushError(Exception):
    """A one-line, user-facing error."""


def fits(free: int, pending: int, size: int, reserve: int) -> bool:
    """The fit rule: free − pending − this ≥ reserve.

    `free` is the device's free space, `pending` what Syncthing still has to send it
    (needBytes), `size` the title being checked.
    """
    return free - pending - size >= reserve


@dataclass
class Item:
    id: str
    name: str
    type: str = "Movie"
    series_id: str | None = None
    season_id: str | None = None


@dataclass
class Result:
    rel: str
    status: str  # sent | already | removed | absent
    size: int = 0


class Engine:
    def __init__(self, data_root: str, jellyfin, syncthing=None, devices: dict | None = None,
                 media: str = "media", push: str = "push", owner: tuple[int, int] | None = (99, 100),
                 lock_dir: str | None = None):
        """`jellyfin.item_for(library_path) -> Item | None`; `syncthing.scan(folder, subs)`.
        `devices` maps device name → {"folder": syncthing folder id, ...}."""
        self.data = os.path.abspath(data_root)
        self.media = os.path.join(self.data, media)
        self.push = os.path.join(self.data, push)
        self.jf = jellyfin
        self.st = syncthing
        self.devices = devices or {}
        self.owner = owner
        self.lock_dir = lock_dir or self.push
        self._devmap: dict[str, str] | None = None
        self._devmap_at = 0.0

    # ---- paths -------------------------------------------------------------------
    def device_dir(self, device: str) -> str:
        if device not in self.devices:
            raise PushError(f"unknown device '{device}'")
        return os.path.join(self.push, device)

    def rel_of(self, path: str) -> str:
        """Library-relative path of a library file, a pushed file, or an already-relative path."""
        p = path
        if os.path.isabs(p):
            p = os.path.normpath(p)
            if p.startswith(self.media + os.sep):
                p = p[len(self.media) + 1:]
            elif p.startswith(self.push + os.sep):
                p = p[len(self.push) + 1:].split(os.sep, 1)[-1]
            else:
                raise PushError(f"not in the media library: {path}")
        p = os.path.normpath(p)
        if p.startswith("..") or os.path.isabs(p):
            raise PushError(f"bad path: {path}")
        return p

    def dev_rel(self, rel: str) -> str:
        """The path the device actually gets: every component cleaned for Android. Idempotent."""
        parts = [clean_name(part) for part in rel.split(os.sep) if part and part != "."]
        return os.sep.join(parts)

    def _dev_paths(self) -> dict[str, str]:
        """Cleaned device path → library-relative path, rebuilt from Jellyfin's index."""
        now = time.monotonic()
        if self._devmap is None or now - self._devmap_at > DEV_TTL:
            m = {}
            for path in self.jf.paths():
                rel = os.path.relpath(path, self.media)
                if rel.startswith(".."):
                    continue
                m[self.dev_rel(rel)] = rel
            self._devmap, self._devmap_at = m, now
        return self._devmap

    def lib_rel(self, rel: str) -> str | None:
        """Library-relative path behind a device path (a cleaned name maps back; a plain one is itself)."""
        if os.path.isfile(os.path.join(self.media, rel)):
            return rel
        return self._dev_paths().get(self.dev_rel(rel))

    def expand(self, paths: list[str], device: str | None = None) -> list[str]:
        """Relative video paths for a mix of files and folders (a film's folder, a season, a whole
        series). Folders are looked up in the library, or in the device folder when `device` is given."""
        base = self.device_dir(device) if device else self.media
        out: list[str] = []
        for p in paths:
            rel = self.rel_of(p)
            full = os.path.join(base, rel)
            if device and not os.path.isdir(full):
                full = os.path.join(base, self.dev_rel(rel))  # given as a library path
            if os.path.isdir(full):
                for dirpath, dirnames, filenames in os.walk(full):
                    dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                    out += [os.path.relpath(os.path.join(dirpath, n), base) for n in sorted(filenames)
                            if not n.startswith(".") and n.lower().endswith(VIDEO)]
            else:
                out.append(rel)
        return list(dict.fromkeys(out))

    def _sidecars(self, directory: str, video_name: str) -> list[str]:
        stem = os.path.splitext(video_name)[0]
        try:
            names = os.listdir(directory)
        except FileNotFoundError:
            return []
        return sorted(n for n in names
                      if n != video_name and n.startswith(stem + ".") and n.lower().endswith(SUBS))

    # ---- locking -----------------------------------------------------------------
    @contextmanager
    def _lock(self, device: str):
        os.makedirs(self.lock_dir, exist_ok=True)
        with open(os.path.join(self.lock_dir, f".lock-{device}"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _mkdirs(self, root: str, rel_dir: str) -> None:
        cur = root
        for part in [p for p in rel_dir.split(os.sep) if p]:
            cur = os.path.join(cur, part)
            if not os.path.isdir(cur):
                os.mkdir(cur)
                if self.owner:
                    try:
                        os.chown(cur, *self.owner)
                    except PermissionError:
                        pass

    # ---- queries -----------------------------------------------------------------
    def on_device(self, device: str, path: str) -> bool:
        """Is this title linked into the device folder? Accepts a library or a device path."""
        rel = self.rel_of(path)
        lib = self.lib_rel(rel) or rel
        src = os.path.join(self.media, lib)
        root = self.device_dir(device)
        for cand in (self.dev_rel(lib), rel):
            dst = os.path.join(root, cand)
            if os.path.exists(dst) and os.path.exists(src) and os.path.samefile(dst, src):
                return True
        return False

    def size_of(self, path: str) -> int:
        """Bytes a send would add on the device: the video plus its subtitles."""
        rel = self.rel_of(path)
        src = os.path.join(self.media, rel)
        if not os.path.isfile(src):
            raise PushError(f"no such file: {rel}")
        d = os.path.dirname(src)
        return os.path.getsize(src) + sum(os.path.getsize(os.path.join(d, n))
                                          for n in self._sidecars(d, os.path.basename(src)))

    def pushed(self, device: str) -> list[str]:
        """Library-relative paths of the videos in the device folder."""
        root = self.device_dir(device)
        out = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for n in sorted(filenames):
                if not n.startswith(".") and n.lower().endswith(VIDEO):
                    out.append(os.path.relpath(os.path.join(dirpath, n), root))
        return out

    # ---- changes -----------------------------------------------------------------
    def send(self, device: str, paths: list[str]) -> list[Result]:
        """Hardlink each video (and its subtitles) into the device folder, then rebuild the manifest.
        All paths are checked before anything is linked, so a bad one changes nothing."""
        root = self.device_dir(device)
        rels = [self.rel_of(p) for p in paths]
        for rel in rels:
            if not rel.lower().endswith(VIDEO):
                raise PushError(f"not a video file: {rel}")
            src = os.path.join(self.media, rel)
            if not os.path.isfile(src):
                raise PushError(f"no such file: {rel}")
            if self.jf.item_for(src) is None:
                raise PushError(f"Jellyfin doesn't know this file yet: {os.path.basename(rel)}")
        results, touched = [], []
        with self._lock(device):
            for rel in rels:
                if self.on_device(device, rel):
                    results.append(Result(rel, "already"))
                    continue
                src = os.path.join(self.media, rel)
                sdir, vname = os.path.split(src)
                drel = self.dev_rel(rel)
                self._mkdirs(root, os.path.dirname(drel))
                size = 0
                for name in [vname] + self._sidecars(sdir, vname):
                    s = os.path.join(sdir, name)
                    d = os.path.join(root, os.path.dirname(drel), clean_name(name))
                    if os.path.exists(d):
                        if os.path.samefile(s, d):
                            size += os.path.getsize(s)
                            continue
                        os.unlink(d)  # a stale copy that isn't the library file
                    try:
                        os.link(s, d)
                    except OSError as e:
                        raise PushError(f"hardlink failed for {name}: {e.strerror}") from e
                    size += os.path.getsize(s)
                results.append(Result(rel, "sent", size))
                touched.append(os.path.dirname(drel))
            self._write_manifest(device)
        self._scan(device, touched)
        return results

    def remove(self, device: str, paths: list[str]) -> list[Result]:
        """Unlink each video and its subtitles from the device folder. The library file is untouched."""
        root = self.device_dir(device)
        rels = [self.rel_of(p) for p in paths]
        results, touched = [], []
        with self._lock(device):
            for rel in rels:
                d = next((os.path.join(root, c) for c in (self.dev_rel(rel), rel)
                          if os.path.exists(os.path.join(root, c))), None)
                if d is None:
                    results.append(Result(rel, "absent"))
                    continue
                ddir, vname = os.path.split(d)
                size = 0
                for name in [vname] + self._sidecars(ddir, vname):
                    p = os.path.join(ddir, name)
                    size += os.path.getsize(p)
                    os.unlink(p)
                self._prune(root, ddir)
                results.append(Result(rel, "removed", size))
                touched.append(os.path.relpath(ddir, root))
            self._write_manifest(device)
        self._scan(device, touched)
        return results

    def _prune(self, root: str, directory: str) -> None:
        while os.path.normpath(directory) != os.path.normpath(root):
            try:
                os.rmdir(directory)  # only succeeds when empty
            except OSError:
                return
            directory = os.path.dirname(directory)

    # ---- manifest ----------------------------------------------------------------
    def read_manifest(self, device: str) -> dict:
        try:
            with open(os.path.join(self.device_dir(device), MANIFEST)) as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {"version": 1, "items": []}

    def build_manifest(self, device: str) -> tuple[dict, list[str]]:
        """Manifest for what is in the folder now, plus the files no Jellyfin item was found for.
        A file Jellyfin can't place keeps its entry from the previous manifest, if it had one."""
        root = self.device_dir(device)
        old = {e["path"]: e for e in self.read_manifest(device).get("items", []) if "path" in e}
        items, unknown = [], []
        for rel in self.pushed(device):
            size = os.path.getsize(os.path.join(root, rel))
            it = self.jf.item_for(os.path.join(self.media, rel))
            if it is None:
                lib = self.lib_rel(rel)  # a cleaned device name still maps back to its item
                it = self.jf.item_for(os.path.join(self.media, lib)) if lib else None
            if it is not None:
                items.append({"path": rel, "itemId": it.id, "size": size, "name": it.name})
            elif rel in old and old[rel].get("itemId"):
                items.append({**old[rel], "size": size})
            else:
                unknown.append(rel)
        return {"version": 1, "items": items}, unknown

    def _write_manifest(self, device: str) -> list[str]:
        root = self.device_dir(device)
        manifest, unknown = self.build_manifest(device)
        tmp = os.path.join(root, MANIFEST_TMP)
        with open(tmp, "w") as f:
            json.dump(manifest, f, indent=1, ensure_ascii=False)
        if self.owner:
            try:
                os.chown(tmp, *self.owner)
            except PermissionError:
                pass
        os.replace(tmp, os.path.join(root, MANIFEST))
        self.unknown = unknown
        return unknown

    def rewrite_manifest(self, device: str) -> list[str]:
        with self._lock(device):
            unknown = self._write_manifest(device)
        self._scan(device, [])
        return unknown

    def _scan(self, device: str, dirs: list[str]) -> None:
        """Ask Syncthing to scan what changed now instead of at its next interval
        (the NAS hash-scan alone takes ~65 s per 5 GB, so don't add a wait on top)."""
        if self.st is None:
            return
        folder = self.devices[device]["folder"]
        subs = sorted({d for d in dirs if d} | {MANIFEST})
        try:
            self.st.scan(folder, subs)
        except Exception:
            pass  # Syncthing's own rescan interval picks it up anyway
