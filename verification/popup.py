from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://localhost:8770/")
    pg.wait_for_selector(".route-card", timeout=60000)
    pg.wait_for_timeout(3000)
    box = pg.locator(".map").bounding_box()
    found = False
    for x in range(int(box["x"]) + 20, int(box["x"] + box["width"]) - 20, 6):
        for y in range(int(box["y"]) + 150, int(box["y"]) + 600, 6):
            pass
    # scan along the route band
    for y in range(330, 560, 4):
        for x in range(440, 1460, 4):
            pg.mouse.click(x, y)
            if pg.locator(".cp-popup").count():
                found = True
                break
        if found:
            break
    pg.wait_for_timeout(500)
    print("popup", found)
    if found:
        print(pg.locator(".cp-popup").inner_text())
    pg.screenshot(path="verification/07_checkpoint_popup.png")
    print("errors", errs)
    b.close()
