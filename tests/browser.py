"""Run against the local release container with Chromium installed."""
from playwright.sync_api import sync_playwright, expect


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    for width, height in [(1440, 960), (390, 844)]:
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto("http://127.0.0.1:8000/")
        expect(page.locator("#units")).to_have_text("54 bikes")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width > 1000:
            page.screenshot(path="screens/desk.png")
        page.locator("#advisor").click()
        expect(page.locator("#body")).to_contain_text("1250 m is the shortest")
        if width > 1000:
            page.screenshot(path="screens/advisor.png")
        page.locator("#body button").click()
        expect(page.locator("#units")).to_have_text("100 bikes")
        page.locator("#reset").click()
        expect(page.locator("#units")).to_have_text("54 bikes")
        page.locator("#routes button").first.click()
        expect(page.locator("#inspector")).to_contain_text("Tøyenbekken")
        page.locator("#review").click()
        expect(page.locator("#body button")).to_be_disabled()
        page.locator("#body input").check()
        with page.expect_download() as pending:
            page.locator("#body button").click()
        assert len(pending.value.path().read_text().splitlines()) == 15
        page.locator("#close").click()
        page.locator("#apply").click()
        expect(page.locator("#units")).to_have_text("100 bikes")
        page.locator("button[data-mode=forecast]").click()
        expect(page.locator("#summary")).to_contain_text("Estimated")
        page.locator("#evaluate").click()
        expect(page.locator("#body")).to_contain_text("2.1165")
        if width > 1000:
            page.screenshot(path="screens/evaluation.png")
        page.keyboard.press("Escape")
        page.locator("#reset").click()
        expect(page.locator("#units")).to_have_text("54 bikes")
        assert not errors, errors
        print(f"Verified controls and CSV at {width}x{height}")
        page.close()
    browser.close()
