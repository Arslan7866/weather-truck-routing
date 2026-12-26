from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 900})
    pg.goto("http://localhost:8765/")
    pg.wait_for_selector(".route-card", timeout=60000)
    pg.wait_for_timeout(3000)
    print(pg.eval_on_selector_all(".endpoint-icon", "els => els.map(e => [e.className, e.innerText, e.style.transform])"))
    print(pg.eval_on_selector_all(".route-card .route-name", "els => els.map(e => e.innerText)"))
    b.close()
