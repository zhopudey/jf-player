# C4 check: search → series → pick 3 of 8 episodes → send to Tab; then the 3 are removed again via the API.
# Same container setup as shot.py.
import json, time, urllib.request
from playwright.sync_api import sync_playwright
U = "http://10.0.10.40:8097"
def api(m, p, b=None):
    r = urllib.request.Request(U + p, data=json.dumps(b).encode() if b else None, method=m)
    return json.load(urllib.request.urlopen(r))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(U + "/#/browse"); pg.fill("#q", "spider"); pg.wait_for_timeout(1500)
    pg.screenshot(path="/shot/c4-search.png", full_page=True)
    pg.click("text=Spider-Noir"); pg.wait_for_timeout(1500)
    pg.click(".seg button:has-text('Tab')"); pg.wait_for_timeout(300)
    for n in ("E02", "E05", "E07"):
        pg.check(f"li:has(.name:text-matches('^{n} ')) input")
    pg.wait_for_timeout(300); pg.screenshot(path="/shot/c4-picked.png", full_page=True)
    print("bar:", pg.inner_text(".sendbar"))
    pg.click("[data-act=send-eps]"); pg.wait_for_timeout(2500)
    print("after:", pg.inner_text(".sendbar"))
    pg.screenshot(path="/shot/c4-sent.png", full_page=True)
    rels = [r["path"] for r in api("GET", "/api/items?device=tab") if "Spider-Noir" in r["path"]]
    print("on tab folder:", [r.split(" - ")[1] for r in rels])
    pg.goto(U + "/#/pick?path=" + urllib.request.quote("/mnt/user/data/media/tv-shows-english/Spider-Noir (2026)/Season 01") + "&device=phone")
    pg.wait_for_timeout(2000); print("deep link →", pg.url.split("#")[1][:60], "| seg on:", pg.inner_text(".seg button.on"))
    pg.goto(U + "/#/browse?q=prisoners"); pg.wait_for_timeout(1500); pg.click(".results a >> nth=0"); pg.wait_for_timeout(1500)
    pg.screenshot(path="/shot/c4-film.png", full_page=True)
    print("film:", pg.inner_text(".card")[:200].replace("\n", " | "))
    print("remove:", [r["status"] for r in api("POST", "/api/remove", {"device": "tab", "paths": rels})["results"]])
    print("errors", errs); b.close()
