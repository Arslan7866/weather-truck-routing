"""Headless browser check: load, console errors, routes, heatmap, slider smoothness."""
import json
import sys

from playwright.sync_api import sync_playwright

url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765/"
out = "verification"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1500, "height": 900})
    problems = []
    api_calls = []
    page.on("console", lambda m: problems.append(m.type + ": " + m.text) if m.type in ("error",) else None)
    page.on("pageerror", lambda e: problems.append("pageerror: " + str(e)))
    page.on("request", lambda r: api_calls.append(r.url) if "/api/" in r.url else None)

    page.goto(url)
    page.wait_for_selector(".route-card", timeout=90000)
    page.wait_for_timeout(3500)
    page.screenshot(path=f"{out}/01_default.png")

    cards = page.locator(".route-card").count()
    canvas = page.locator("canvas.weather-heatmap-canvas").count()
    routes_drawn = page.evaluate("document.querySelectorAll('.leaflet-overlay-pane canvas').length")

    # Scrub the slider across all 49 hours and record frame gaps.
    calls_before = len(api_calls)
    perf = page.evaluate(
        """async () => {
            const slider = document.querySelector('input[aria-label="Forecast hour"]');
            const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
            const frames = [];
            let last = performance.now();
            let running = true;
            const tick = (t) => { frames.push(t - last); last = t; if (running) requestAnimationFrame(tick); };
            requestAnimationFrame(tick);
            const labels = [];
            for (let h = 0; h <= 48; h++) {
                setter.call(slider, String(h));
                slider.dispatchEvent(new Event('input', { bubbles: true }));
                await new Promise(r => setTimeout(r, 40));
                labels.push(document.querySelector('.forecast-time strong').innerText);
            }
            for (let h = 48; h >= 0; h -= 2) {
                setter.call(slider, String(h));
                slider.dispatchEvent(new Event('input', { bubbles: true }));
                await new Promise(r => setTimeout(r, 16));
            }
            await new Promise(r => setTimeout(r, 200));
            running = false;
            const gaps = frames.slice(2);
            return {
                frames: gaps.length,
                max_gap_ms: Math.max(...gaps),
                avg_gap_ms: gaps.reduce((a, b) => a + b, 0) / gaps.length,
                gaps_over_34ms: gaps.filter(g => g > 34).length,
                first_label: labels[0],
                last_label: labels[labels.length - 1],
            };
        }"""
    )
    calls_during_scrub = len(api_calls) - calls_before

    # Move slider to +24h and capture heatmap modes.
    slider = page.locator('input[aria-label="Forecast hour"]')
    slider.fill("24")
    page.wait_for_timeout(800)
    page.screenshot(path=f"{out}/02_plus24h_risk.png")
    for mode in ("Wind", "Rain", "Snow"):
        page.get_by_role("radio", name=mode, exact=True).click()
        page.wait_for_timeout(600)
        page.screenshot(path=f"{out}/03_plus24h_{mode.lower()}.png")
    page.get_by_role("radio", name="Composite risk").click()

    # Popup on a checkpoint.
    page.evaluate(
        """() => {
            const c = document.querySelector('.leaflet-overlay-pane canvas');
        }"""
    )
    page.locator(".leaflet-marker-icon").first.click()
    page.wait_for_timeout(500)
    popup = page.locator(".cp-popup").count()
    page.screenshot(path=f"{out}/04_endpoint_tooltip.png")
    page.keyboard.press("Escape")

    # Heavy load preset to exercise load rules, and 10 mile interval.
    page.get_by_role("button", name="45,000 lb").click()
    page.get_by_role("radio", name="10 mi").click()
    page.get_by_role("button", name="Plan routes").click()
    page.wait_for_timeout(6000)
    page.locator(".sidebar").evaluate("e => e.scrollTop = 520")
    page.wait_for_timeout(400)
    page.screenshot(path=f"{out}/05_45000lb_10mi.png")
    rows = page.locator(".checkpoints tbody tr").count()
    escalated = page.locator("tr.escalated").count()

    # Pan and zoom while heatmap is shown.
    box = page.locator(".map").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 150, box["y"] + box["height"] / 2 + 60, steps=15)
    page.mouse.up()
    page.mouse.wheel(0, -300)
    page.wait_for_timeout(1500)
    page.screenshot(path=f"{out}/06_after_pan_zoom.png")

    result = {
        "route_cards": cards,
        "heatmap_canvas": canvas,
        "overlay_canvas": routes_drawn,
        "scrub": perf,
        "api_calls_during_scrub": calls_during_scrub,
        "popup_opened": popup,
        "checkpoint_rows_10mi": rows,
        "escalated_rows": escalated,
        "console_errors": problems,
    }
    print(json.dumps(result, indent=2))
    browser.close()
