"""CLI over the engine, for testing on the NAS until the API (C2) exists.

    python -m pushapp [-c config.json] ls|manifest <device>
    python -m pushapp [-c config.json] send|remove <device> <path>...
    python -m pushapp [-c config.json] pending <device>

Config (JSON; lives in appdata on .40, not in the repo, because it holds API keys):
    {"data": "/data",
     "jellyfin": {"url": "http://10.0.10.40:8096", "key": "..."},
     "syncthing": {"url": "http://10.0.10.40:8384", "key": "..."},
     "devices": {"tab": {"folder": "u554i-2u8xk", "id": "H5LABQG-...", "reserve_gb": 10}, ...}}
"""
import argparse
import json
import os
import sys

from .clients import Jellyfin, Syncthing
from .engine import GB, Engine, PushError


def load(path: str) -> tuple[Engine, dict]:
    with open(path) as f:
        cfg = json.load(f)
    st = Syncthing(**cfg["syncthing"])
    eng = Engine(cfg.get("data", "/data"), Jellyfin(**cfg["jellyfin"]), st, cfg["devices"],
                 lock_dir=os.path.dirname(os.path.abspath(path)))
    return eng, cfg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pushapp")
    ap.add_argument("-c", "--config", default=os.environ.get("PUSH_CONFIG", "/config/config.json"))
    ap.add_argument("cmd", choices=["ls", "manifest", "send", "remove", "pending"])
    ap.add_argument("device")
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args(argv)
    eng, cfg = load(a.config)
    try:
        if a.cmd == "ls":
            for rel in eng.pushed(a.device):
                print(rel)
        elif a.cmd == "manifest":
            for rel in eng.rewrite_manifest(a.device):
                print("not in Jellyfin:", rel)
            print(json.dumps(eng.read_manifest(a.device), indent=1, ensure_ascii=False))
        elif a.cmd == "pending":
            d = cfg["devices"][a.device]
            print(f'{eng.st.need_bytes(d["folder"], d["id"]) / GB:.2f} GB')
        else:
            if not a.paths:
                ap.error("give at least one path")
            fn = eng.send if a.cmd == "send" else eng.remove
            for r in fn(a.device, a.paths):
                print(f"{r.status:8} {r.size / GB:6.2f} GB  {r.rel}")
    except PushError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
