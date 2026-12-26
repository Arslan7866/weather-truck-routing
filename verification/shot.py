import sys, json
from playwright.sync_api import sync_playwright
url = sys.argv[1]; out = sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 900})
    errs = []
    pg.on("console", lambda m: errs.append(m.type + ": " + m.text) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.goto(url)
    pg.wait_for_selector(".route-card", timeout=60000)
    pg.wait_for_timeout(4000)
    pg.screenshot(path=out)
    print(json.dumps(errs))
    print("cards", pg.locator(".route-card").count(), "paths", pg.locator("path.leaflet-interactive").count())
    b.close()
