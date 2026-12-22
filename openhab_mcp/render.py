"""Screenshots of Main UI pages and personal widgets.

Connects to a headless Chrome over the Chrome DevTools Protocol (for example the
``chromedp/headless-shell`` image running next to this server) and opens the page in
the Main UI. Personal widgets have no URL of their own: they are placed on a temporary,
hidden page that is deleted again after the screenshot.

Configuration:

* ``OPENHAB_RENDER_CDP_URL`` – DevTools endpoint of the browser, e.g. ``http://chrome:9222``
* ``OPENHAB_RENDER_UI_URL`` – base URL of the Main UI as the browser reaches it
  (defaults to ``OPENHAB_URL``)
* ``OPENHAB_RENDER_USERNAME`` / ``OPENHAB_RENDER_PASSWORD`` – optional account (a plain
  user is enough) for installations that require a login to view pages
"""

import asyncio
import ipaddress
import socket
import uuid
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urlparse, urlunparse

PREVIEW_PREFIX = "mcp_preview_"
PAGE_SELECTOR = ".page-current .page-content"
MIN_WIDTH, MAX_WIDTH = 320, 2560
MIN_HEIGHT, MAX_HEIGHT = 400, 4000


class RenderError(RuntimeError):
    pass


def cdp_endpoint(url: str) -> str:
    """Chrome only accepts DevTools connections whose Host header is an IP or localhost: resolve names."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    try:
        ipaddress.ip_address(host)
        return url
    except ValueError:
        pass
    if host == "localhost":
        return url
    ip = socket.gethostbyname(host)
    netloc = ip + (f":{parsed.port}" if parsed.port else "")
    return urlunparse(parsed._replace(netloc=netloc))


def preview_page(widget_uid: str, props: Optional[Dict[str, Any]], page_uid: str) -> Dict[str, Any]:
    return {
        "uid": page_uid,
        "component": "oh-layout-page",
        "config": {"label": widget_uid, "sidebar": False},
        "tags": ["mcp-preview"],
        # widgets on layout pages live in block > row > column
        "slots": {"default": [{
            "component": "oh-block",
            "slots": {"default": [{
                "component": "oh-grid-row",
                "slots": {"default": [{
                    "component": "oh-grid-col",
                    "slots": {"default": [{"component": f"widget:{widget_uid}", "config": dict(props or {})}]},
                }]},
            }]},
        }]},
    }


class UiRenderer:
    def __init__(self, cdp_url: str, ui_url: str, username: Optional[str] = None, password: Optional[str] = None):
        self.cdp_url = cdp_url
        self.ui_url = ui_url.rstrip("/")
        self.username = username
        self.password = password

    async def _login(self, page) -> None:
        if not (self.username and self.password):
            raise RenderError("the Main UI asks for a login; set OPENHAB_RENDER_USERNAME/OPENHAB_RENDER_PASSWORD "
                              "(a plain user account is enough)")
        await page.fill("input[name=username]", self.username)
        await page.fill("input[name=password]", self.password)
        await page.click("input[type=submit], input[type=Submit], button[type=submit]", no_wait_after=True)
        try:
            await page.wait_for_url(lambda u: "/auth" not in u, timeout=15000)
        except Exception:
            raise RenderError("login to the Main UI failed (check OPENHAB_RENDER_USERNAME/PASSWORD)")

    async def screenshot(self, path: str, width: int, height: int, dark: bool, full_page: bool,
                         scale: float, settle_ms: int) -> Tuple[bytes, str]:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RenderError("playwright is not installed in this server image")
        width = max(MIN_WIDTH, min(MAX_WIDTH, int(width)))
        height = max(MIN_HEIGHT, min(MAX_HEIGHT, int(height)))
        scale = max(1.0, min(3.0, float(scale)))
        url = f"{self.ui_url}{path}"
        async with async_playwright() as p:
            try:
                browser = await p.chromium.connect_over_cdp(cdp_endpoint(self.cdp_url), timeout=15000)
            except Exception as e:
                raise RenderError(f"cannot reach the browser at {self.cdp_url}: {e}")
            context = await browser.new_context(viewport={"width": width, "height": height},
                                                device_scale_factor=scale,
                                                color_scheme="dark" if dark else "light")
            try:
                page = await context.new_page()
                # the Main UI keeps an event stream open, so "networkidle" is never reached
                await page.goto(url, wait_until="load", timeout=30000)
                await page.wait_for_timeout(500)
                if "/auth" in page.url:
                    await self._login(page)
                    if path not in page.url:
                        await page.goto(url, wait_until="load", timeout=30000)
                if "/setup-wizard" in page.url:
                    raise RenderError("the Main UI shows the setup wizard (no 'overview' page yet)")
                try:
                    await page.wait_for_selector(PAGE_SELECTOR, timeout=15000)
                except Exception:
                    raise RenderError(f"page did not render within 15 s (now at {page.url})")
                await page.wait_for_timeout(max(0, min(10000, int(settle_ms))))
                png = await page.screenshot(full_page=full_page, type="png")
                return png, page.url
            finally:
                await context.close()
                await browser.close()


async def render_component(renderer: UiRenderer, client: Any, kind: str, uid: str,
                           widget_props: Optional[Dict[str, Any]] = None, **opts: Any) -> Tuple[bytes, Dict[str, Any]]:
    """Renders a page, or a widget on a temporary page. Returns PNG bytes and metadata."""
    if kind == "page":
        if client.get_ui_component("ui:page", uid) is None:
            raise RenderError(f"page '{uid}' not found")
        png, url = await renderer.screenshot(f"/page/{uid}", **opts)
        return png, {"kind": kind, "uid": uid, "url": url}
    if kind == "widget":
        if client.get_ui_component("ui:widget", uid) is None:
            raise RenderError(f"widget '{uid}' not found")
        page_uid = PREVIEW_PREFIX + uuid.uuid4().hex[:10]
        await asyncio.to_thread(client.create_ui_component, "ui:page", preview_page(uid, widget_props, page_uid))
        try:
            png, url = await renderer.screenshot(f"/page/{page_uid}", **opts)
        finally:
            await asyncio.to_thread(client.delete_ui_component, "ui:page", page_uid)
        return png, {"kind": kind, "uid": uid, "preview_page": page_uid}
    raise RenderError("kind must be 'page' or 'widget'")
