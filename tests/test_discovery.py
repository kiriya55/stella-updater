import json

import pytest
from test_bootstrap import CONFIG, encrypted_response

from self_dl.bootstrap import ResourceSettings
from self_dl.discovery import Captures, load_cookies


def test_cookie_json_and_netscape_http_only_are_supported(tmp_path):
    path = tmp_path / "cookies.txt"
    path.write_text(
        "# Netscape HTTP Cookie File\n#HttpOnly_.dmm.com\tTRUE\t/\tTRUE\t0\tsession\tsecret\n",
        encoding="utf-8",
    )
    cookies = load_cookies(path)
    assert cookies[0]["name"] == "session" and cookies[0]["httpOnly"] is True
    assert "expires" not in cookies[0]
    path.write_text(
        json.dumps(
            {
                "cookies": [
                    {
                        "name": "session",
                        "value": "secret",
                        "domain": ".dmm.com",
                        "path": "/",
                        "sameSite": "no_restriction",
                    }
                ]
            }
        )
    )
    assert load_cookies(path)[0]["sameSite"] == "None"


def test_cookie_unrelated_domains_rejected(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(
        json.dumps(
            [{"name": "x", "value": "secret", "domain": ".example.com", "path": "/"}]
        )
    )
    with pytest.raises(ValueError):
        load_cookies(path)


def test_capture_requires_exact_config_endpoint_and_matching_catalog():
    captures = Captures()
    captures.observe(
        "https://prod.app.siprj.com/login.php", 200, encrypted_response(CONFIG)
    )
    assert captures.config is None
    captures.observe(
        "https://prod.app.siprj.com/i.php", 200, encrypted_response(CONFIG)
    )
    assert captures.config.resource_version == CONFIG["res_version"]
    captures.observe(
        "https://cdn.app.siprj.com/wrong/Addressables/WebGL/catalog_2.4.0.bin",
        200,
        b"catalog",
    )
    with pytest.raises(ValueError):
        captures.result()
    config = ResourceSettings.from_mapping(CONFIG)
    captures.observe(config.catalog_url, 200, b"catalog")
    assert captures.result()[0].catalog_name == "catalog_2.4.0.bin"
