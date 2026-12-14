"""Optional real-browser smoke test. Uses a random loopback port and disposable data."""

import os
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import sync_playwright

from cortex.accounts import Accounts
from cortex.api import create_app


def check(page):
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto("/")
    if os.getenv("CORTEX_TEST_REDIS_URL"):
        page.click("#scratch summary")
        page.fill("#draft", "Pack lunch")
        page.click("#jot .primary")
        page.locator("#recent li").wait_for()
        page.select_option("#profile", "personal")
        page.click("#scratch summary")
        page.get_by_text("No temporary notes.").wait_for()
        page.select_option("#profile", "practice")
        page.click("#scratch summary")
        page.locator("#recent li").wait_for()
        page.click("#clearScratch")
        page.get_by_text("No temporary notes.").wait_for()
        page.click("#scratch summary")
    page.click("#examples")
    page.wait_for_selector("#result .match")
    assert "RNNs" in page.inner_text("#result")
    if os.getenv("CORTEX_SCREENSHOT"):
        page.screenshot(path=os.environ["CORTEX_SCREENSHOT"], full_page=True)
    page.click("#studio > summary")
    page.click("#settings summary")
    page.select_option("#rankModel", "fusion")
    page.click("#configure")
    assert page.input_value("#mode") == "fusion"
    page.click("#analytics")
    page.locator("#findings meter").first.wait_for()
    page.click("#journey")
    page.locator("#findings article").first.wait_for()
    page.fill("#trial", "I like oranges.")
    page.click("#inspect")
    page.locator("#findings strong").get_by_text("add · interest").wait_for()
    page.fill("#trial", "What am I learning?")
    page.click("#compare")
    page.wait_for_function(
        "document.querySelectorAll('#findings article').length === 5"
    )
    assert "Meaning" in page.inner_text("#findings")
    page.click("#studio > summary")
    page.select_option("#mode", "advanced")
    page.locator(".explain summary").first.click()
    page.get_by_text("Expanded query", exact=False).first.wait_for()
    page.fill("#note", "I am learning recurrent neural networks (RNNs).")
    page.click("#save")
    page.get_by_text("5 saved").wait_for()
    page.click("#read .primary")
    page.locator(".explain summary").first.click()
    page.click("#digestPanel summary")
    page.click("#pack button")
    page.locator("#digestResult article").first.wait_for()
    if os.getenv("CORTEX_RANK_IMAGE"):
        page.screenshot(path=os.environ["CORTEX_RANK_IMAGE"], full_page=True)
    page.click("#digestPanel summary")
    page.locator("#notes article").first.get_by_text("Delete").click()
    page.get_by_text("4 saved").wait_for()
    page.locator("#notes select").first.select_option("1")
    page.wait_for_function(
        "document.querySelector('#notes select').value==='1' && !document.querySelector('#notes select').disabled"
    )
    page.select_option("#mode", "keyword")
    page.get_by_text("No match.", exact=False).wait_for()
    page.select_option("#profile", "personal")
    page.get_by_text("0 saved").wait_for()
    page.click("#conversation summary")
    page.select_option("#method", "minilm")
    page.fill("#transcript", "User: I relocated to Delhi.")
    page.click("#preview")
    page.get_by_text("MiniLM matched", exact=False).wait_for()
    assert not page.locator("#review input").is_checked()
    page.select_option("#method", "rules")
    page.click("#sample")
    page.click("#preview")
    page.click("#apply")
    page.get_by_text("3 saved").wait_for()
    page.fill("#query", "Where do I live?")
    page.click("#ask")
    page.locator("#result").get_by_text("I live in Pune.").wait_for()
    page.fill("#query", "Where was I born?")
    page.click("#ask")
    page.locator("#result").get_by_text("No clear answer.", exact=False).wait_for()
    assert not page.locator("#result article").count()
    page.select_option("#method", "flan")
    page.fill("#transcript", "User: I live in Mumbai.")
    page.click("#preview")
    page.get_by_text("FLAN-T5 suggests", exact=False).wait_for()
    assert not page.locator("#review input").is_checked()
    page.select_option("#method", "rules")
    page.fill("#transcript", "User: I now live in Mumbai.")
    page.click("#preview")
    page.locator("#review input").check()
    page.locator("#review select").select_option(index=1)
    page.click("#apply")
    page.locator("#notes").get_by_text("I now live in Mumbai.").wait_for()
    page.click("#log summary")
    page.fill("#query", "Pune")
    page.locator("#timeline article").filter(has_text="I live in Pune.").locator(
        "button"
    ).click()
    page.locator("#result").get_by_text("I live in Pune.").wait_for()
    page.fill("#query", "Where was I born?")
    page.click("#ask")
    page.locator("#result").get_by_text("No clear answer.", exact=False).wait_for()
    assert not page.locator("#result article").count()
    page.click("#now")
    page.get_by_text("No match.", exact=False).wait_for()
    with page.expect_download() as exported:
        page.click("#export")
    assert "Mumbai" in exported.value.path().read_text()
    page.locator("#notes article").first.get_by_text("Delete").click()
    page.get_by_text("2 saved").wait_for()
    page.set_viewport_size({"width": 375, "height": 800})
    assert page.evaluate("document.body.scrollWidth") <= 375
    assert not errors, errors


def shared_check(page):
    page.set_default_timeout(6000)
    page.goto("/")

    def sign_in(name):
        page.fill("#username", name)
        page.fill("#password", "test only password")
        page.click("#login button")
        page.get_by_text("0 saved").wait_for()

    sign_in("alice")
    page.on("dialog", lambda dialog: dialog.accept())
    page.click("#developer summary")
    page.fill("#keyLabel", "Browser test")
    page.click("#issue button")
    page.wait_for_selector("#secretPanel:not([hidden])")
    assert page.input_value("#newSecret").startswith("ctx_")
    page.click("#hideSecret")
    assert not page.input_value("#newSecret")
    page.click("#grants button")
    page.wait_for_selector("#grants button", state="detached")
    page.click("#developer summary")
    page.fill("#note", "I am building Cortex using Python.")
    page.click("#save")
    page.get_by_text("1 saved").wait_for()
    page.click("#network summary")
    page.get_by_text("2 relationships").wait_for()
    page.locator("#nodeMap").get_by_text("Cortex", exact=True).click()
    page.locator("#nodeMap").get_by_text("Python", exact=True).click()
    page.get_by_text("1 relationship").wait_for()
    page.click("#links summary")
    page.locator("#links").get_by_text("I am building Cortex using Python.").wait_for()
    page.click("#pathForm button")
    page.locator("#pathResult b").get_by_text("Python").wait_for()
    page.click("#allNodes")
    page.locator("#links summary").first.click()
    if os.getenv("CORTEX_GRAPH_IMAGE"):
        page.screenshot(path=os.environ["CORTEX_GRAPH_IMAGE"], full_page=True)
    for i, city in enumerate(("Oslo", "Rome"), 2):
        page.fill("#note", f"I live in {city}.")
        page.click("#save")
        page.get_by_text(f"{i} saved").wait_for()
    page.click("#studio > summary")
    page.click("#synthesis")
    page.locator("#findings summary").get_by_text(
        "Needs review", exact=False
    ).first.wait_for()
    page.click("#consolidate")
    page.locator("#findings button").get_by_text("Keep this quote").first.click()
    page.get_by_text("2 saved", exact=True).wait_for()
    page.locator("#findings button").get_by_text("Undo choice").click()
    page.get_by_text("3 saved", exact=True).wait_for()
    page.click("#logout")
    sign_in("bobby")
    page.click("#network summary")
    page.get_by_text("0 relationships").wait_for()
    assert not page.locator("#links article").count()
    page.click("#logout")
    page.wait_for_selector("#login")


def exercise(mode, workflow):
    with TemporaryDirectory() as tmp, socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1", 0))
        path = Path(tmp) / "scratch.sqlite"
        if mode == "accounts":
            for name in ("alice", "bobby"):
                Accounts(path).manage(name, "create", "test only password")
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(
                    path, mode=mode, redis_url=os.getenv("CORTEX_TEST_REDIS_URL")
                ),
                log_level="warning",
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
            workflow(
                browser.new_page(base_url=f"http://127.0.0.1:{sock.getsockname()[1]}")
            )
            browser.close()
            print("Browser workflow passed")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def background_check():
    from examples.background_demo import demo_apps

    with demo_apps() as (device, peer, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width": 375, "height": 800})
        page.set_default_timeout(10000)
        page.goto(device.origin)
        page.locator("#syncPanel").wait_for()
        page.click("#syncToggle")
        page.get_by_role("button", name="Resume", exact=True).wait_for()
        assert device.sync_status()["state"] == "paused"
        page.fill("#note", "Draft still here.")
        peer.remember("I enjoy music.")
        page.click("#syncToggle")
        page.get_by_role("button", name="Pause", exact=True).wait_for()
        page.click("#syncNow")
        page.wait_for_function(
            "document.querySelector('#syncState').textContent==='waiting'"
        )
        page.click("#syncReload")
        page.get_by_text("I enjoy music.", exact=True).wait_for()
        assert page.input_value("#note") == "Draft still here."
        assert page.evaluate("document.body.scrollWidth") <= 375
        page.select_option("#profile", "personal")
        page.locator("#syncPanel").wait_for(state="hidden")
        browser.close()
        print("Background dashboard passed")


if __name__ == "__main__":
    background_check()
    exercise("local", check)
    exercise("accounts", shared_check)
