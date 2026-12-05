"""Real Chromium navigation against the existing Next app and an isolated API.

Run after `npm --prefix apps/web run build`; installs and external providers
are deliberately not part of this script. All balances are local simulations.
"""
from __future__ import annotations

import base64
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from browser_layout import layout, layout_snapshot, scroll_layout

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "browser-proof"
BASE = "http://127.0.0.1:3000"
API = "http://127.0.0.1:8000"
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")


def ready(url, process):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Local test server exited: {process.returncode}")
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Local test server not ready: {url}")


def stop(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def act(locator, touch):
    if touch:
        locator.tap()
    else:
        locator.click()


def navigate(page, target, touch):
    if touch:
        link = page.locator(f'nav a[href="{target}"]')
        if not link.is_visible():
            act(page.locator("nav summary"), True)
        act(link, True)
    else:
        act(page.locator(f'aside a[href="{target}"]'), False)
    expect(page).to_have_url(BASE + target)


def get(context, path):
    response = context.request.get(API + path)
    assert response.ok, (path, response.status, response.text())
    return response.json()


def case(browser, name, width, height, touch, reduced, temporary):
    env = {**os.environ, "DATABASE_URL": "sqlite+aiosqlite:///" + str(temporary / (name + ".db")),
           "STORAGE_DIR": str(temporary / (name + "-images")), "CORS_ORIGINS": BASE,
           "KALSHI_API_KEY_ID": "", "KALSHI_PRIVATE_KEY": ""}
    process = None
    context = None
    page = None
    errors = []
    receipt = {"case": name, "viewport": {"width": width, "height": height},
               "touch": touch, "reducedMotion": reduced, "mode": "simulation"}
    with (OUTPUT / (name + "-api.log")).open("w") as log:
        try:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"],
                                       cwd=ROOT / "backend", env=env, stdout=log, stderr=subprocess.STDOUT)
            ready(API + "/api/health", process)
            context = browser.new_context(viewport={"width": width, "height": height}, has_touch=touch,
                                          is_mobile=touch, reduced_motion="reduce" if reduced else "no-preference")
            context.add_init_script("""(() => {
              const Native = window.WebSocket; window.__proofSockets = [];
              window.WebSocket = class extends Native {
                constructor(...args) { super(...args); window.__proofSockets.push(this); }
              };
            })();""")
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(BASE, wait_until="domcontentloaded")
            expect(page.get_by_text("Simulation API ready", exact=True)).to_be_visible()
            navigate(page, "/wallet", touch)
            expect(page.get_by_role("heading", name="Quark Wallet", exact=True)).to_be_visible()
            act(page.get_by_role("button", name="Deep Mode", exact=True), touch)
            expect(page.get_by_role("button", name="Queue", exact=True)).to_be_visible()
            before = get(context, "/api/cefi/account")["mganga_balance"]
            defi_before = get(context, "/api/defi/wallet/TRD-8F7C-29D1")["mwanjesa_balance"]
            page.get_by_label("Batch action", exact=True).select_option("bridge")
            page.get_by_label("Batch amount (MGANGA)", exact=True).fill("100")
            with page.expect_response(lambda response: response.url.endswith("/api/wallet/batch") and response.request.method == "POST") as pending:
                act(page.get_by_role("button", name="Queue", exact=True), touch)
            assert pending.value.ok, pending.value.text()
            execute = page.get_by_role("button", name="Execute (1)", exact=True)
            expect(execute).to_be_enabled()
            with page.expect_response(lambda response: response.url.endswith("/api/wallet/batch/execute")) as pending:
                act(execute, touch)
            applied = pending.value.json()
            assert pending.value.ok and applied["executed"] == 1 and applied["mode"] == "simulation", applied
            expect(page.get_by_role("button", name="Execute (0)", exact=True)).to_be_disabled()
            assert math.isclose(get(context, "/api/cefi/account")["mganga_balance"], before - 100, abs_tol=1e-7)
            assert math.isclose(get(context, "/api/defi/wallet/TRD-8F7C-29D1")["mwanjesa_balance"], defi_before + 98, abs_tol=1e-7)
            receipt["walletLayout"] = layout(page)
            receipt["stage"] = "wallet-keyboard-scroll"
            receipt["walletScroll"] = scroll_layout(page)
            page.screenshot(path=str(OUTPUT / (name + "-wallet.png")))

            navigate(page, "/trade", touch)
            expect(page.get_by_role("heading", name="TessExchange", exact=True)).to_be_visible()
            page.get_by_label("Order amount", exact=True).fill("0.001")
            page.get_by_label("Order type", exact=True).select_option("limit")
            cash = get(context, "/api/cefi/account")["mganga_balance"]
            place = page.get_by_role("button", name="Place Order", exact=True)
            with page.expect_response(lambda response: response.url.endswith("/api/cefi/orders") and response.request.method == "POST") as pending:
                if touch:
                    place.tap()
                else:
                    place.focus()
                    page.keyboard.press("Enter")
            assert pending.value.ok, pending.value.text()
            assert get(context, "/api/cefi/account")["mganga_balance"] < cash
            with page.expect_response(lambda response: "/api/cefi/orders/" in response.url and response.url.endswith("/cancel")) as pending:
                act(page.get_by_role("button", name="Cancel", exact=True).first, touch)
            assert pending.value.ok, pending.value.text()
            assert math.isclose(get(context, "/api/cefi/account")["mganga_balance"], cash, abs_tol=1e-7)
            receipt["tradeLayout"] = layout(page)
            receipt["stage"] = "trade-keyboard-scroll"
            receipt["tradeScroll"] = scroll_layout(page)
            navigate(page, "/wallet", touch)
            page.wait_for_timeout(5500)
            receipt["remainingSockets"] = page.evaluate("window.__proofSockets.filter(socket => socket.readyState === WebSocket.OPEN).length")
            assert receipt["remainingSockets"] == 1, receipt

            navigate(page, "/relics", touch)
            expect(page.get_by_role("heading", name="Living Relics Studio", exact=True)).to_be_visible()
            act(page.get_by_role("button", name="+ Capture Relic", exact=True), touch)
            relic_name = "Verified " + name
            page.get_by_placeholder("Relic Name", exact=True).fill(relic_name)
            with page.expect_response(lambda response: response.url.endswith("/api/storage/upload")) as pending:
                page.locator('input[type="file"]').set_input_files({"name": "pixel.png", "mimeType": "image/png", "buffer": PIXEL})
            upload = pending.value.json()
            assert pending.value.ok and upload["storage"] == "local", upload
            expect(page.locator('img[alt="preview"]')).to_be_visible()
            page.wait_for_function("document.querySelector('img[alt=preview]')?.naturalWidth === 1")
            returned = context.request.get(upload["url"])
            assert returned.ok and returned.body() == PIXEL
            with page.expect_response(lambda response: response.url.endswith("/api/defi/relics/mint")) as pending:
                act(page.get_by_role("button", name="Submit for Validation", exact=True), touch)
            assert pending.value.ok, pending.value.text()
            expect(page.get_by_role("heading", name=relic_name, exact=True)).to_be_visible()
            receipt["relicLayout"] = layout(page)
            receipt["stage"] = "relic-keyboard-scroll"
            receipt["relicScroll"] = scroll_layout(page)

            navigate(page, "/rewards", touch)
            claim = page.get_by_role("button", name="Claim available rewards", exact=True)
            expect(claim).to_be_enabled()
            with page.expect_response(lambda response: response.url.endswith("/api/rewards/claim")) as pending:
                act(claim, touch)
            reward = pending.value.json()
            assert pending.value.ok and reward["claimed_mwanjesa"] > 0, reward
            expect(claim).to_be_disabled()
            assert get(context, "/api/rewards/")["total_claimable"] == 0
            assert "undefined" not in page.locator("body").inner_text()
            receipt["rewardsLayout"] = layout(page)
            receipt["stage"] = "rewards-keyboard-scroll"
            receipt["rewardsScroll"] = scroll_layout(page)

            receipt["stage"] = "4d-activation"
            dimension = page.get_by_role("button", name="4D", exact=True)
            with page.expect_response(lambda response: response.url.endswith("/api/omniverse/dimension") and response.request.method == "POST") as pending:
                if touch:
                    dimension.tap()
                else:
                    dimension.focus()
                    page.keyboard.press("Enter")
            selected = pending.value.json()
            assert pending.value.ok and selected["dimension"] == 4, selected
            expect(dimension).to_have_attribute("aria-pressed", "true")
            page.wait_for_function("document.querySelector('main').classList.contains('dim-4')")
            assert get(context, "/api/omniverse/status")["dimension"] == 4
            canvas = page.locator('canvas[aria-hidden="true"]')
            expect(canvas).to_be_visible()
            page.wait_for_function("""() => {
              const canvas = document.querySelector('canvas[aria-hidden="true"]');
              if (!canvas) return false;
              return canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height)
                .data.some((value, index) => index % 4 === 3 && value > 0);
            }""")
            if reduced:
                first = canvas.evaluate("canvas => canvas.toDataURL()")
                page.wait_for_timeout(300)
                assert canvas.evaluate("canvas => canvas.toDataURL()") == first
            assert canvas.count() == 1
            receipt["dimension"] = selected
            receipt["dimensionLayout"] = layout(page)
            receipt["stage"] = "4d-keyboard-scroll"
            receipt["dimensionScroll"] = scroll_layout(page)
            page.screenshot(path=str(OUTPUT / (name + "-result.png")))
            assert not errors, errors
            receipt.update(status="passed", stage="completed", pageErrors=errors, localImageBytes=len(PIXEL),
                           batchExecuted=applied["executed"], renderer="existing TesseractField canvas")
        except Exception as error:
            receipt.update(status="failed", error=str(error), pageErrors=errors)
            if page is not None:
                try:
                    page.screenshot(path=str(OUTPUT / (name + "-failed.png")))
                    (OUTPUT / (name + "-failed.html")).write_text(page.content())
                    receipt["diagnostics"] = {"layout": layout_snapshot(page),
                        "page": page.evaluate("({url:location.href,active:document.activeElement?.outerHTML,dimension:document.querySelector('main')?.className})")}
                except Exception as capture_error:
                    receipt["captureError"] = str(capture_error)
        finally:
            if context is not None:
                context.close()
            stop(process)
    return receipt


def main():
    OUTPUT.mkdir(exist_ok=True)
    report = {"cases": [], "mode": "local simulation", "externalExecution": False}
    process = None
    try:
        report["commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        with (OUTPUT / "next.log").open("w") as log, tempfile.TemporaryDirectory(prefix="tesschain-browser-") as temporary:
            process = subprocess.Popen(["node", "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "--port", "3000"],
                                       cwd=ROOT / "apps/web", stdout=log, stderr=subprocess.STDOUT)
            ready(BASE, process)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    for config in [("desktop", 1440, 960, False, False), ("phone", 390, 844, True, False),
                                   ("small-phone", 320, 740, True, False), ("reduced-motion", 390, 844, True, True)]:
                        report["cases"].append(case(browser, *config, Path(temporary)))
                finally:
                    browser.close()
        report["passed"] = len(report["cases"]) == 4 and all(item["status"] == "passed" for item in report["cases"])
    except Exception as error:
        report.update(passed=False, error=str(error))
    finally:
        stop(process)
        (OUTPUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
