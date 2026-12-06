# UI check for the Devices page (PUSH_PLAN C3). Run in a throwaway python:3.12-slim container on .40 with
# playwright==1.49.1 + `playwright install chromium` and the Chromium libs from apt (Debian trixie names: libnss3
# libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libgbm1 libasound2t64 libpango-1.0-0 libcairo2 libxkbcommon0
# libxcomposite1 libxdamage1 libxrandr2 fonts-noto-core); `--with-deps` fails on trixie. Output to /shot.
import sys, time
from playwright.sync_api import sync_playwright
url, out = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, vp, scheme in [("phone", {"width": 412, "height": 915}, "light"), ("desk", {"width": 1100, "height": 900}, "dark")]:
        pg = b.new_page(viewport=vp, color_scheme=scheme, device_scale_factor=2 if name=="phone" else 1)
        errs = []; pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url); pg.wait_for_timeout(2500)
        pg.screenshot(path=f"{out}-{name}.png", full_page=True)
        sw = pg.evaluate("document.documentElement.scrollWidth"); print(name, "scrollWidth", sw, "errors", errs)
    b.close()
