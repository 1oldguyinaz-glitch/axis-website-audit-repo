from pathlib import Path
import json
import os
import re
from playwright.sync_api import sync_playwright
from axe_playwright_python.sync_playwright import Axe

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "a14-browser-results"
OUT.mkdir(exist_ok=True)
BASE = os.getenv("AXIS_TEST_BASE", "http://127.0.0.1:8765")
WIDTHS = [320, 390, 768, 1440]
results = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    # V16: exercise normal-page upsell selection in both Chromium and WebKit.
    for engine in (p.chromium, p.webkit):
        mobile = engine.launch(headless=True)
        for width, height in [(693, 320), (390, 450), (320, 568), (390, 844)]:
            popup = mobile.new_page(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True)
            errors = []
            popup.on("pageerror", lambda error: errors.append(str(error)))
            popup.goto(BASE + "/angry.html#buy", wait_until="domcontentloaded")
            popup.locator("#buy-now").tap()
            popup.locator("#upgrade-dialog").wait_for(state="visible")
            assert popup.locator("dialog").count() == 0
            assert popup.evaluate("document.documentElement.scrollHeight > innerHeight")
            rows = popup.locator("#upgrade-dialog .upgrade-choice")
            assert rows.count() == 9
            for i in range(9):
                row = rows.nth(i)
                row.scroll_into_view_if_needed()
                assert row.bounding_box()["height"] >= 60
                row.tap()
                assert row.get_attribute("aria-pressed") == "true"
            assert popup.locator("#upgrade-upfront").inner_text() == "$1,497"
            assert popup.locator("#upgrade-monthly").inner_text() == "$2,342/mo"
            rows.nth(1).tap()
            assert rows.nth(1).get_attribute("aria-pressed") == "false"
            rows.nth(1).tap()
            popup.locator("#upgrade-request").tap()
            popup.locator("#cart-dialog").wait_for(state="visible")
            assert popup.locator("#cart-lines .cart-line").count() == 10
            popup.locator("#cart-edit").tap()
            popup.locator("#upgrade-dialog").wait_for(state="visible")
            assert popup.locator('#upgrade-dialog [aria-pressed="true"]').count() == 9
            popup.locator("#upgrade-skip").tap()
            popup.locator("#cart-dialog").wait_for(state="visible")
            assert popup.locator("#cart-upfront").inner_text() == "$500"
            assert popup.locator("#cart-monthly").inner_text() == "$0/mo"
            assert not errors, errors
            popup.close()
        mobile.close()
        print("V16 mobile checkout passed: " + engine.name, flush=True)
    for width in WIDTHS:
        page = browser.new_page(viewport={"width": width, "height": 950}, device_scale_factor=1)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        # Prevent all lead submissions; this suite uses sample data only.
        page.route("https://script.google.com/**", lambda route: route.abort())
        page.route("https://script.googleusercontent.com/**", lambda route: route.abort())
        for industry in ("landing", "restaurant", "plumbing", "tree"):
            errors.clear()
            url = BASE + ("/angry.html" if industry == "landing" else "/redesigns.html#" + industry)
            page.goto(url, wait_until="domcontentloaded")
            page.locator("h1").wait_for()
            page.evaluate("""async () => {
                document.querySelectorAll('img').forEach(x => x.loading='eager');
                await Promise.race([Promise.all([...document.images].map(x => x.decode().catch(()=>{}))),new Promise(r=>setTimeout(r,12000))]);
            }""")
            bad_images = page.evaluate("""() => [...document.images].filter(x=>!x.complete || !x.naturalWidth || x.classList.contains('image-failed')).map(x=>x.alt)""")
            overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth+1")
            page.screenshot(path=str(OUT / f"{industry}-{width}.png"), full_page=True, animations="disabled")
            axe = Axe().run(page)
            violations = [{"id": v["id"], "impact": v.get("impact"), "nodes": len(v["nodes"])} for v in axe.response.get("violations", [])]
            functional = []
            if industry == "landing":
                assert "$500" in page.locator(".price").inner_text()
                assert "$500" in page.locator(".closing-action strong").inner_text()
                assert page.locator("#buy-now").get_attribute("href") == "#upgrades"
                assert page.locator('a[href*="buy.stripe.com"]').count() == 0
                schema = json.loads(page.locator('script[type="application/ld+json"]').inner_text())
                assert "offers" not in schema  # Preview is not an active payment offer.
                for tab in ("work", "seo", "buy", "audit"):
                    page.locator(f".tab-bar [data-nav={tab}]").click()
                    page.locator(f"#view-{tab}").wait_for(state="visible")
                    assert page.locator(".tab-bar [aria-current=page]").get_attribute("data-nav") == tab
                    assert page.locator(".view:visible").count() == 1
                    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth+1")
                    page.screenshot(path=str(OUT / f"landing-{tab}-{width}.png"), full_page=True, animations="disabled")
                    tab_axe = Axe().run(page)
                    violations.extend({"id": v["id"], "impact": v.get("impact"), "nodes": len(v["nodes"]), "view": tab} for v in tab_axe.response.get("violations", []))
                    if tab == "work":
                        for niche in ("plumbing", "tree", "restaurant"):
                            page.locator(f".compare-tabs [data-industry={niche}]").click()
                            assert page.locator("#try-redesign").get_attribute("href").endswith("#" + niche)
                            page.locator("#before-img").evaluate("img => img.decode()")
                            page.locator("#after-img").evaluate("img => img.decode()")
                        page.locator("#split").evaluate("el => {el.value=72;el.dispatchEvent(new Event('input'))}")
                        assert page.locator("#compare").evaluate("el => el.style.getPropertyValue('--split')") == "72%"
                    elif tab == "seo":
                        page.locator("[data-search=after]").click()
                        assert "Pickup in Seattle" in page.locator("#search-title").inner_text()
                        assert page.get_by_role("link",name=re.compile("Take me there")).get_attribute("href").startswith("https://www.google.com/maps/dir/")
                    elif tab == "buy":
                        assert page.locator("#buy-now").is_visible()
                        page.locator("#buy-now").click()
                        page.locator("#upgrade-dialog").wait_for(state="visible")
                        assert page.locator("#upgrade-upfront").inner_text() == "$500"
                        page.locator('[data-upgrade="reception"]').click()
                        assert page.locator("#upgrade-upfront").inner_text() == "$1,497"
                        assert page.locator("#upgrade-monthly").inner_text() == "$399/mo"
                        page.locator("#upgrade-request").click()
                        page.locator("#cart-dialog").wait_for(state="visible")
                        assert page.locator("#cart-upfront").inner_text() == "$1,497"
                        page.locator("#cart-edit").click()
                        page.locator("#upgrade-dialog").wait_for(state="visible")
                        page.locator("#upgrade-skip").click()
                        page.locator("#cart-dialog").wait_for(state="visible")
                        assert page.locator("#cart-upfront").inner_text() == "$500"
                        assert page.locator("#cart-monthly").inner_text() == "$0/mo"
                        page.locator("#cart-close").click()
                        page.locator("#view-buy").wait_for(state="visible")
                    else:
                        page.locator("#missed").fill("10")
                        page.locator("#sale").fill("100")
                        page.locator("#close-rate").fill("50")
                        assert page.locator("#lost-value").inner_text() == "$2,165"
                functional.append("bottom tabs, comparison slider, SEO simulator, revenue calculator, checkout link")
                assert page.locator("#lead-form").is_visible()
                page.locator("input[name=name]").fill("Sample tester")
                page.locator("input[name=email]").fill("sample@example.com")
                page.locator("input[name=website]").fill("invalid")
                page.locator("input[name=consent]").check()
                # Invalid URL must never reach the external endpoint.
                page.locator("#lead-form button[type=submit]").click()
                assert page.locator("#form-status").inner_text() in ("Enter a valid public website address.", "Contact form is not configured.")
                functional.append("audit link, form validation")
            else:
                assert page.locator('meta[name="robots"]').get_attribute("content") == "noindex,follow"
                if industry != "restaurant":
                    assert page.locator("#directions-link").count() == 0
                    assert page.get_by_role("link", name="Check service availability →").count() == 1
                page.locator("#jump").click()
                page.locator("#filters button").nth(1).click()
                assert page.locator("#filters button[aria-pressed=true]").count() == 1
                page.locator("[data-add]").first.click()
                assert page.locator("#summary li").count() == 1
                if industry == "restaurant":
                    assert page.locator("#directions-link").get_attribute("href").startswith("https://www.google.com/maps/dir/?api=1&destination=")
                    page.locator("#load-map").click()
                    assert page.locator("#map-box iframe").get_attribute("src").startswith("https://maps.google.com/maps?")
                    page.locator("[data-add]").first.click()
                    assert page.locator("#summary li").count() == 2
                    assert "$10.00" in page.locator("#summary").inner_text()
                page.locator("#demo-form input[name=name]").fill("Sample tester")
                if industry != "restaurant":
                    page.locator("#demo-form input[name=area]").fill("00000")
                page.locator("#demo-form button[type=submit]").click()
                assert "Nothing was sent or charged" in page.locator("#status").inner_text()
                page.locator("[data-remove]").first.click()
                assert page.locator("#summary li").count() == (1 if industry == "restaurant" else 0)
                functional.append("filter, select/add, preview, remove")
            results.append({"page": industry, "width": width, "overflow": overflow, "broken_images": bad_images, "errors": list(errors), "accessibility_violations": violations, "functional": functional})
        page.close()
    browser.close()
(OUT / "report.json").write_text(json.dumps(results, indent=2))
print(json.dumps(results, indent=2))
assert all(not (x["overflow"] or x["broken_images"] or x["errors"] or x["accessibility_violations"]) for x in results), "A14 browser acceptance failed; inspect report and screenshots"
