# Live C3 test: sends two Spider-Noir S01 episodes to the tab via the API, records the queue, then removes
# every Spider-Noir title through the page (multi-select + two-tap confirm). Same container setup as shot.py,
# plus the season folder mounted read-only at /data_media_s1.
import json, sys, time, urllib.request
from playwright.sync_api import sync_playwright
U = "http://10.0.10.40:8097"
S = "/data/media/tv-shows-english/Spider-Noir (2026)/Season 01"
def post(p, b):
    r = urllib.request.Request(U + p, data=json.dumps(b).encode(), method="POST"); return json.load(urllib.request.urlopen(r))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(U); pg.wait_for_timeout(1500)
    import os
    eps = sorted(n for n in os.listdir("/data_media_s1") if n.endswith(".mkv"))[3:5]
    print("send", [r["status"] for r in post("/api/send", {"device": "tab", "paths": [S + "/" + n for n in eps]})["results"]])
    t0 = time.time(); shots = 0
    while time.time() - t0 < 120:
        pg.wait_for_timeout(3000)
        txt = pg.inner_text("#dev-tab")
        q = "Queue" in txt or "QUEUE" in txt
        print(f"{time.time()-t0:5.0f}s", " | ".join(l for l in txt.splitlines() if any(k in l for k in ("left", "Sending", "Queued", "Preparing", "Stalled", "Waiting"))), "|", pg.inner_text("#alive"))
        if q and shots < 2:
            pg.screenshot(path=f"/shot/live-q{shots}.png", full_page=True); shots += 1
        if not q and time.time() - t0 > 10: break
    for n in eps:
        pg.locator(f"#dev-tab li:has-text(\"{n[:20]}\")").first  # warm
    boxes = pg.locator("#dev-tab input[type=checkbox]")
    names = pg.locator("#dev-tab li .name").all_inner_texts()
    for i, nm in enumerate(names):
        if "Spider-Noir" in nm: boxes.nth(i).check()
    pg.wait_for_timeout(300); pg.screenshot(path="/shot/live-sel.png", full_page=True)
    pg.click("[data-act=remove-sel]"); pg.wait_for_timeout(300)
    print("confirm label:", pg.inner_text("[data-act=remove-sel]"))
    pg.click("[data-act=remove-sel]")
    for i in range(10):
        pg.wait_for_timeout(1500)
        metas = [l for l in pg.inner_text("#dev-tab").splitlines() if "Remov" in l or "Gone" in l]
        print(f"rm+{(i+1)*1.5:.1f}s", metas)
        if i in (0, 3): pg.screenshot(path=f"/shot/live-rm{i}.png", full_page=True)
    print("errors", errs); b.close()
