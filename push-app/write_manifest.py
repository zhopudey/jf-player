#!/usr/bin/env python3
"""Interim manifest writer (PUSH_PLAN E2 test; C1 replaces it).

Lists the video files in /mnt/user/data/push/<device>/ on vaikuntha, matches each
to a Jellyfin item by file name, and writes <device>/.jfpush.json, which Moonfin reads.
Usage: write_manifest.py phone|tab
"""
import json, os, subprocess, sys, urllib.request, urllib.parse

NAS = "root@10.0.10.40"
ROOT = "/mnt/user/data/push"
JF = "http://10.0.10.40:8096"
KEY = open(os.path.expanduser("~/.config/push/jellyfin.key")).read().strip()
VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".webm")


def jf(path, **q):
    url = f"{JF}{path}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers={"Authorization": f'MediaBrowser Token="{KEY}"'})
    return json.load(urllib.request.urlopen(req, timeout=60))


def main(dev):
    out = subprocess.run(["ssh", NAS, f"cd {ROOT}/{dev} && find . -type f -printf '%s\\t%P\\n'"],
                         capture_output=True, text=True, check=True).stdout
    files = [(int(s), p) for s, p in (l.split("\t", 1) for l in out.splitlines())
             if p.lower().endswith(VIDEO)]
    items = jf("/Items", Recursive="true", IncludeItemTypes="Movie,Episode", Fields="Path")["Items"]
    by_name = {}
    for it in items:
        if it.get("Path"):
            by_name.setdefault(os.path.basename(it["Path"]), it)
    entries, missing = [], []
    for size, rel in files:
        it = by_name.get(os.path.basename(rel))
        if not it:
            missing.append(rel); continue
        name = it["Name"] if it["Type"] == "Movie" else f'{it.get("SeriesName")} S{it.get("ParentIndexNumber",0):02}E{it.get("IndexNumber",0):02}'
        entries.append({"path": rel, "itemId": it["Id"], "size": size, "name": name})
    manifest = json.dumps({"version": 1, "items": entries}, indent=1)
    subprocess.run(["ssh", NAS, f"cat > {ROOT}/{dev}/.jfpush.json && chown nobody:users {ROOT}/{dev}/.jfpush.json"],
                   input=manifest, text=True, check=True)
    for e in entries: print(f'{e["name"]:40} {e["size"]/2**30:5.1f} GB  {e["itemId"]}')
    for m in missing: print("NOT IN JELLYFIN:", m)


if __name__ == "__main__":
    main(sys.argv[1])
