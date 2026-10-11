"""Contrôles navigateur : RPG_BROWSER_URL et Chromium Playwright requis."""
import os
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright

EDITION = "dnd5e-srd-5.2.1"


@pytest.mark.skipif(not os.environ.get("RPG_BROWSER_URL"), reason="Serveur local de test non demandé")
def test_browser_mobile_htmx_and_facade_values():
    base = os.environ["RPG_BROWSER_URL"].rstrip("/")
    origin = urlparse(base).netloc
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors, external = [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda request: external.append(request.url) if urlparse(request.url).netloc != origin else None)
        for path in ("/?lang=fr", f"/{EDITION}?lang=fr", f"/{EDITION}/s/equipment/weapons/mastery-properties?lang=fr", f"/{EDITION}/spell?lang=fr", f"/{EDITION}/spell/fireball?lang=fr", f"/{EDITION}/monster/wolf?lang=fr", f"/{EDITION}/magic_item/amulet-of-health?lang=fr", "/search?q=fireball&lang=fr", "/api/docs"):
            response = page.goto(base + path)
            assert response.status == 200
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), path
        for typ, slug, field in (("spell", "fireball", "level"), ("monster", "wolf", "ac")):
            entity = page.request.get(base + f"/api/v1/editions/{EDITION}/entities/{typ}/{slug}?lang=fr").json()["data"]
            page.goto(base + f"/{EDITION}/{typ}/{slug}?lang=fr")
            assert page.locator("h1").inner_text() == entity["name"]
            assert page.locator(f'[data-field="{field}"]').inner_text() == str(entity["data"][field])
        page.goto(base + f"/{EDITION}/spell?lang=fr")
        page.locator('[name="level"]').fill("3")
        page.wait_for_url("**level=3**")
        page.locator('[data-entity-id="spell/fireball"]').wait_for()
        api = page.request.get(base + f"/api/v1/editions/{EDITION}/entities?type=spell&level=3&lang=fr").json()
        names = page.locator("#results .result h2").all_inner_texts()
        assert names == [e["name"] for e in api["items"]]
        page.locator(".language").click()
        assert page.locator("html").get_attribute("lang") == "en"
        assert "level=3" in page.url
        page.screenshot(path="/tmp/rpg-mobile.png", full_page=True)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(base + f"/{EDITION}/spell/fireball?lang=fr")
        page.screenshot(path="/tmp/rpg-desktop.png", full_page=True)
        assert not errors, errors
        assert not external, external
        browser.close()
