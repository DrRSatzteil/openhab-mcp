import asyncio

import pytest

from openhab_mcp import render
from openhab_mcp.render import (PREVIEW_PREFIX, RenderError, cdp_endpoint, is_allowed_request, parse_click,
                                preview_page, render_component)


def test_cdp_endpoint_keeps_ip_and_localhost():
    assert cdp_endpoint("http://127.0.0.1:9222") == "http://127.0.0.1:9222"
    assert cdp_endpoint("http://localhost:9222") == "http://localhost:9222"


def test_cdp_endpoint_resolves_names(monkeypatch):
    monkeypatch.setattr(render.socket, "gethostbyname", lambda h: "172.18.0.5")
    assert cdp_endpoint("http://chrome:9222") == "http://172.18.0.5:9222"


def test_preview_page_places_widget_in_grid():
    page = preview_page("card", {"item": "X"}, PREVIEW_PREFIX + "abc")
    col = page["slots"]["default"][0]["slots"]["default"][0]["slots"]["default"][0]
    assert col["component"] == "oh-grid-col"
    assert col["slots"]["default"] == [{"component": "widget:card", "config": {"item": "X"}}]
    assert page["config"]["sidebar"] is False


class FakeRenderer:
    def __init__(self, fail=False):
        self.paths, self.fail = [], fail

    async def screenshot(self, path, **opts):
        self.paths.append(path)
        if self.fail:
            raise RenderError("boom")
        return b"png", "http://ui" + path, {"blocked_requests": []}


class FakeClient:
    def __init__(self):
        self.pages = {"home": {}}
        self.widgets = {"card": {}}
        self.created, self.deleted = [], []

    def get_ui_component(self, ns, uid):
        return (self.pages if ns == "ui:page" else self.widgets).get(uid)

    def create_ui_component(self, ns, data):
        self.created.append(data["uid"])

    def delete_ui_component(self, ns, uid):
        self.deleted.append(uid)


def test_render_page_and_missing():
    client, r = FakeClient(), FakeRenderer()
    png, meta = asyncio.run(render_component(r, client, "page", "home"))
    assert png == b"png" and r.paths == ["/page/home"]
    with pytest.raises(RenderError, match="not found"):
        asyncio.run(render_component(r, client, "page", "nope"))


@pytest.mark.parametrize("fail", [False, True])
def test_widget_preview_page_is_always_deleted(fail):
    client, r = FakeClient(), FakeRenderer(fail)
    if fail:
        with pytest.raises(RenderError):
            asyncio.run(render_component(r, client, "widget", "card", {"item": "X"}))
    else:
        asyncio.run(render_component(r, client, "widget", "card", {"item": "X"}))
    assert client.created and client.created == client.deleted
    assert client.created[0].startswith(PREVIEW_PREFIX)


@pytest.mark.parametrize("method,url,ok", [
    ("GET", "http://oh/rest/items/X", True),
    ("POST", "http://oh/rest/items/X", False),
    ("PUT", "http://oh/rest/items/X/state", False),
    ("PUT", "http://oh/rest/ui/components/ui:page/p", False),
    ("POST", "http://oh/rest/rules/r/runnow", False),
    ("POST", "http://oh/rest/events/states/abc", True),
    ("POST", "http://oh/rest/auth/token?useCookie=true", True),
    ("POST", "http://oh/auth", True),
    ("POST", "http://oh/authx", False),
])
def test_request_guard(method, url, ok):
    assert is_allowed_request(method, url) is ok


def test_parse_click():
    assert parse_click("Wohnzimmer") == ("text", "Wohnzimmer")
    assert parse_click("css: .popup .close") == ("css", ".popup .close")
    assert parse_click("key:Escape") == ("key", "Escape")
    with pytest.raises(RenderError):
        parse_click("css:")
