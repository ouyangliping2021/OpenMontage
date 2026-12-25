"""Browser regressions from the Backlot UI bug bash."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

import pytest

ROOT = Path(__file__).resolve().parents[2]

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402


@pytest.fixture(scope="module")
def staged_backlot_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("backlot")
    port = 4897
    env = dict(os.environ)
    env["OPENMONTAGE_PROJECTS_DIR"] = str(root)
    server = subprocess.Popen(
        [sys.executable, "-m", "backlot", "serve", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1):
                break
        except Exception:
            time.sleep(0.2)
    else:
        server.terminate()
        raise RuntimeError("Backlot server did not become healthy")

    try:
        yield f"http://127.0.0.1:{port}", root
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


def test_adaptive_plan_and_pause_on_backlot(staged_backlot_server):
    import yaml
    from lib.checkpoint import init_project, write_checkpoint

    server, root = staged_backlot_server
    plan = yaml.safe_load((ROOT / "examples/production/auto.yaml").read_text())
    plan["limits"] = {"max_revisions": 0}
    init_project("adaptive-board", title="Savings comparison", pipeline_dir=root, production_plan=plan)
    write_checkpoint(root, "adaptive-board", "balances", "failed", {}, error="Recalculate")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"))
        try:
            page = browser.new_page()
            for width in (390, 1280):
                page.set_viewport_size({"width": width, "height": 840})
                page.goto(server + "/p/adaptive-board?static=1", wait_until="networkidle")
                panel = page.locator(".production")
                assert plan["core_strength"] in panel.inner_text()
                assert "revision limit reached" in panel.inner_text()
                assert page.locator(".adaptive .stage").count() == 3
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.locator(".adaptive .stage").nth(1).click()
                page.get_by_text(plan["steps"][1]["goal"], exact=False).first.wait_for(timeout=2500)
        finally:
            browser.close()


def test_backlot_material_confirmation_and_filter(staged_backlot_server):
    import yaml
    from PIL import Image
    from lib.checkpoint import init_project
    from lib.material_inventory import index_materials

    server, root = staged_backlot_server
    data = yaml.safe_load((ROOT / "examples/production/local.yaml").read_text())
    name = "material-library"
    folder = root / name / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (720, 540), "teal").save(folder / "product.png")
    (folder / "manual.md").write_text("PRIVATE DOCUMENT TEXT")
    data["materials"] = [str(folder)]
    project = init_project(name, title="Material test", pipeline_dir=root, production_plan=data)
    index_materials(project)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM"))
        try:
            page = browser.new_page()
            for width, action in [(390, "Confirm"), (1280, "Revoke")]:
                page.set_viewport_size({"width": width, "height": 840})
                page.goto(server + f"/p/{name}?static=1", wait_until="networkidle")
                page.locator(".materials-panel summary").click()
                page.get_by_label("Filter materials").select_option("footage")
                assert page.locator(".material-card").count() == 1
                assert page.locator(".material-card img").evaluate("image => image.decode().then(() => image.naturalWidth > 0)")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.get_by_role("button", name=action, exact=True).click()
                page.get_by_text("Saved · product.png", exact=True).wait_for(timeout=4000)
                assert "PRIVATE DOCUMENT TEXT" not in page.locator("body").inner_text()
                page.get_by_label("Filter materials").select_option("all")
                page.get_by_label("Search materials").fill("manual")
                assert page.locator(".material-card").count() == 1
                page.get_by_label("Search materials").fill("")
        finally:
            browser.close()
