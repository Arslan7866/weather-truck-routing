from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 900})
    pg.goto("http://localhost:8765/")
    pg.wait_for_selector(".route-card", timeout=60000)
    pg.wait_for_timeout(3000)
    print(pg.eval_on_selector_all("path.leaflet-interactive", "els => els.slice(0,6).map(e => [e.getAttribute('fill'), e.getAttribute('stroke'), e.getAttribute('fill-opacity')])"))
    print(pg.eval_on_selector_all(".route-card", "els => els.map(e => e.getBoundingClientRect().height)"))
    pg.locator(".sidebar").evaluate("e => e.scrollTop = 500")
    pg.wait_for_timeout(500)
    pg.screenshot(path="verification/shot_sidebar.png")
    b.close()
