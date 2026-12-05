"""Exercise real Chromium event observation, with network routed to local fixtures."""

import base64
import json

from playwright.sync_api import Browser
from test_bootstrap import CONFIG, encrypted_response

from self_dl.bootstrap import ResourceSettings
from self_dl.discovery import GAME_URL, discover


def test_real_browser_imports_cookie_and_captures_startup_config(monkeypatch, tmp_path):
    config = ResourceSettings.from_mapping(CONFIG)
    wrapper = {
        "https://prod.app.siprj.com/i.php": {
            "rc": 200,
            "body": base64.b64encode(encrypted_response(CONFIG)).decode(),
        }
    }
    original = Browser.new_context

    def context_with_routes(browser, **kwargs):
        context = original(browser, **kwargs)

        def serve(route):
            url = route.request.url
            if url == GAME_URL:
                html = f"<script>fetch('https://osapi.dmm.com/gadgets/makeRequest').then(()=>fetch('{config.catalog_url}'))</script>"
                route.fulfill(status=200, content_type="text/html", body=html)
            elif url.startswith("https://osapi.dmm.com/gadgets/makeRequest"):
                route.fulfill(
                    status=200,
                    headers={"Access-Control-Allow-Origin": "*"},
                    body="throw 1; < don't be evil' >" + json.dumps(wrapper),
                )
            elif url == config.catalog_url:
                route.fulfill(
                    status=200,
                    headers={"Access-Control-Allow-Origin": "*"},
                    body=b"catalog-fixture",
                )
            else:
                route.abort()

        context.route("**/*", serve)
        return context

    monkeypatch.setattr(Browser, "new_context", context_with_routes)
    path = tmp_path / "cookies.json"
    path.write_text(
        json.dumps(
            [{"name": "session", "value": "fixture", "domain": ".dmm.com", "path": "/"}]
        )
    )
    actual, raw = discover(path, timeout=10)
    assert actual.resource_version == CONFIG["res_version"]
    assert raw == b"catalog-fixture"
