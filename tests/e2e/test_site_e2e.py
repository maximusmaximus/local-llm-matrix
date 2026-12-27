from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent.parent
pytestmark = pytest.mark.e2e


def _load_matrix() -> dict:
    return json.loads((ROOT / "data" / "matrix.json").read_text(encoding="utf-8"))


def test_desktop_hydration_filtering_sorting_and_details(site_base_url: str) -> None:
    matrix = _load_matrix()
    console_errors: List[str] = []
    page_errors: List[str] = []
    failed_requests: List[str] = []

    with playwright_sync.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            permissions=["clipboard-read", "clipboard-write"],
        )
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("response", lambda res: failed_requests.append(f"{res.status} {res.url}") if res.status >= 400 else None)

        page.goto(site_base_url, wait_until="networkidle")
        page.wait_for_selector("section.cat-section")

        # Verify static fallback hidden after live hydration and metadata matches JSON
        assert page.locator("#static-fallback").is_hidden()
        assert page.locator("#last-updated-text").inner_text() == matrix["last_updated"]
        assert page.locator("#content-hash-text").inner_text() == matrix["content_hash"][:12]
        assert page.locator(".stat-card").count() == 6
        assert page.locator("section.cat-section").count() == len(matrix["categories"])

        # Switch category tab
        page.locator('button.tab-btn[data-category-id="uncensored_abliterated"]').click()
        assert page.locator("section.cat-section").count() == 1
        assert page.locator('section.cat-section[data-cat-section="uncensored_abliterated"]').is_visible()

        # Back to all & filter by VRAM <= 24GB (RTX 4090)
        page.locator('button.tab-btn[data-category-id="all"]').click()
        page.locator('button[data-vram-filter="24gb"]').click()
        tiers = page.locator("#matrix-root tbody tr").evaluate_all("els => els.map(e => e.getAttribute('data-vram-tier'))")
        assert tiers, "Expected at least one model fitting 24GB"
        assert set(tiers).issubset({"12gb", "16gb", "24gb"})

        # Sort by Lowest VRAM
        page.locator("#sort-select").select_option("vram")
        assert page.locator("#matrix-root tbody tr").count() == len(tiers)

        # Toggle Ollama verified only
        page.locator("#ollama-only").check()
        ollama_rows = page.locator("#matrix-root tbody tr").count()
        assert ollama_rows > 0

        # Search for non-existent model -> empty state + reset
        page.locator("#search-input").fill("zzznonexistentmodel999")
        assert page.locator(".empty-state").is_visible()
        page.locator("#reset-filters-btn").click()
        assert page.locator("section.cat-section").count() == len(matrix["categories"])

        # Expand first model details panel and inspect links
        first_details = page.locator("#matrix-root details.model-details").first
        first_details.locator("summary").click()
        assert first_details.locator(".detail-panel").is_visible()
        hf_href = first_details.locator(".detail-links a").first.get_attribute("href")
        assert hf_href and hf_href.startswith("https://huggingface.co/")

        # Copy pull command button state feedback (wait for async clipboard promise)
        first_copy = page.locator("#matrix-root button.copy-btn").first
        first_copy.click()
        playwright_sync.expect(first_copy).to_have_text("Copied")

        # Upstream health list hydrated
        assert page.locator("#source-health-list .health-item").count() == len(matrix["source_health"])

        browser.close()

    assert not console_errors, f"Console errors: {console_errors}"
    assert not page_errors, f"Page errors: {page_errors}"
    assert not failed_requests, f"Failed requests: {failed_requests}"


def test_mobile_layout_has_no_horizontal_overflow(site_base_url: str) -> None:
    with playwright_sync.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        errors: List[str] = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        page.goto(site_base_url, wait_until="networkidle")
        page.wait_for_selector("section.cat-section")

        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, f"Mobile horizontal overflow detected: {overflow}px"
        assert page.locator("h1").is_visible()
        assert page.locator("#category-tabs button").count() >= 7
        browser.close()

    assert not errors, f"Mobile page errors: {errors}"


def test_graceful_static_fallback_when_json_unavailable(site_base_url: str) -> None:
    with playwright_sync.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.route("**/data/matrix.json", lambda route: route.fulfill(status=503, body="Service Unavailable"))

        page.goto(site_base_url, wait_until="networkidle")
        assert page.locator("#error-banner").is_visible()
        assert page.locator("#static-fallback").is_visible()
        assert page.locator("#static-fallback section.fallback-cat").count() >= 6
        browser.close()
