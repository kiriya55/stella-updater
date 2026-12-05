"""Observe the normal DMM browser startup; do not replay expiring launch tokens."""

import json
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from self_dl.bootstrap import decode_response

GAME_URL = "https://play.games.dmm.com/game/siprj_652934/"


def allowed_domain(domain):
    domain = domain.lstrip(".").lower()
    return any(
        domain == root or domain.endswith("." + root)
        for root in ("dmm.com", "dmm.co.jp", "siprj.com")
    )


def load_cookies(path):
    text = Path(path).read_text("utf-8-sig")
    if text.lstrip().startswith(("{", "[")):
        value = json.loads(text)
        values = value["cookies"] if isinstance(value, dict) else value
    else:
        values = []
        for line in text.splitlines():
            http_only = line.startswith("#HttpOnly_")
            if http_only:
                line = line[len("#HttpOnly_") :]
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 7:
                raise ValueError("Cookie 文件需为浏览器 JSON 或 Netscape 格式")
            domain, _, path_, secure, expiry, name, value = fields
            values.append(
                {
                    "domain": domain,
                    "path": path_,
                    "secure": secure == "TRUE",
                    "expires": float(expiry),
                    "name": name,
                    "value": value,
                    "httpOnly": http_only,
                }
            )
    result = []
    for value in values:
        domain = value.get("domain", "")
        if not allowed_domain(domain):
            raise ValueError("Cookie 文件包含非 DMM/游戏域名；请仅导出相关站点 Cookie")
        item = {
            k: value[k]
            for k in ("name", "value", "domain", "path", "secure", "httpOnly")
            if k in value
        }
        item.setdefault("path", "/")
        same_site = value.get("sameSite", "Lax")
        item["sameSite"] = {
            "no_restriction": "None",
            "unspecified": "Lax",
            "lax": "Lax",
            "strict": "Strict",
            "none": "None",
        }.get(same_site, same_site)
        if item["sameSite"] not in {"None", "Lax", "Strict"}:
            raise ValueError("Cookie sameSite 无效")
        expiry = value.get("expires", value.get("expirationDate", -1))
        if expiry and expiry > 0:
            item["expires"] = float(expiry)
        result.append(item)
    if not result:
        raise ValueError("Cookie 文件为空")
    return result


def proxy_settings(proxy):
    parts = urlsplit(proxy)
    if (
        parts.scheme not in {"http", "https", "socks5"}
        or not parts.hostname
        or not parts.port
    ):
        raise ValueError("代理格式示例：http://127.0.0.1:7890")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    result = {"server": f"{parts.scheme}://{host}:{parts.port}"}
    if parts.username:
        result["username"] = unquote(parts.username)
        result["password"] = unquote(parts.password or "")
    return result


class Captures:
    def __init__(self):
        self.config = None
        self.catalogs = {}

    def interested(self, url):
        parts = urlsplit(url)
        return (
            (parts.hostname == "prod.app.siprj.com" and parts.path == "/i.php")
            or (
                parts.hostname == "osapi.dmm.com"
                and parts.path == "/gadgets/makeRequest"
            )
            or (
                parts.hostname == "cdn.app.siprj.com"
                and parts.path.endswith(".bin")
                and "/Addressables/" in parts.path
            )
        )

    def observe(self, url, status, raw):
        if status != 200 or not self.interested(url):
            return
        if urlsplit(url).hostname == "cdn.app.siprj.com":
            self.catalogs[url.split("?", 1)[0]] = raw
        else:
            try:
                self.config = decode_response(raw)
            except (ValueError, KeyError, TypeError):
                pass

    def result(self):
        if self.config is None:
            raise ValueError("未捕获有效配置；请检查 Cookie、代理及登录状态")
        raw = self.catalogs.get(self.config.catalog_url)
        if self.catalogs and raw is None:
            raise ValueError("配置与捕获的 Catalog 版本不一致")
        return self.config, raw


def discover(
    cookies_file, proxy=None, *, game_url=GAME_URL, timeout=120, headless=True
):
    from playwright.sync_api import sync_playwright

    parts = urlsplit(game_url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or not allowed_domain(parts.hostname)
    ):
        raise ValueError("游戏入口必须是 DMM/游戏站点的 HTTPS URL")
    captures = Captures()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=headless, proxy=proxy_settings(proxy) if proxy else None
        )
        try:
            context = browser.new_context()
            context.add_cookies(load_cookies(cookies_file))

            def observe(response):
                if captures.interested(response.url):
                    try:
                        captures.observe(response.url, response.status, response.body())
                    except Exception:
                        # A cancelled or blocked request is not a configuration response.
                        pass

            context.on("response", observe)
            page = context.new_page()
            page.goto(
                game_url,
                wait_until="domcontentloaded",
                timeout=min(timeout * 1000, 60000),
            )
            deadline = time.monotonic() + timeout
            found_at = None
            while time.monotonic() < deadline:
                page.wait_for_timeout(500)
                if captures.config:
                    found_at = found_at or time.monotonic()
                    if (
                        captures.config.catalog_url in captures.catalogs
                        or time.monotonic() - found_at > 5
                    ):
                        return captures.result()
            raise ValueError(
                "启动超时：未收到有效配置，请更新 Cookie 或使用 --visible 检查登录页面"
            )
        finally:
            browser.close()
