import pytest

from openhab_mcp.ui_components import (UiComponentError, UiComponentManager, UiHistory, referenced_items,
                                       referenced_widgets, sha256_of)

PAGE_YAML = """
uid: energy
component: oh-layout-page
config:
  label: Energie
  sidebar: true
slots:
  default:
    - component: oh-block
      slots:
        default:
          - component: oh-grid-cells
            slots:
              default:
                - component: oh-label-cell
                  config:
                    item: pv_power
                    footer: =items.pv_consumption.displayState
                - component: widget:echo_card
                  config:
                    item: echo_volume
"""


class FakeClient:
    def __init__(self):
        self.store = {"ui:page": {}, "ui:widget": {"echo_card": {"uid": "echo_card", "component": "f7-card"}}}
        self.calls = []

    def get_ui_components(self, ns):
        return list(self.store[ns].values())

    def get_ui_component(self, ns, uid):
        c = self.store[ns].get(uid)
        return dict(c, timestamp="t") if c else None

    def create_ui_component(self, ns, data):
        self.calls.append(("create", ns, data["uid"]))
        self.store[ns][data["uid"]] = data
        return data

    def put_ui_component(self, ns, uid, data):
        self.calls.append(("put", ns, uid))
        self.store[ns][uid] = data
        return data

    def delete_ui_component(self, ns, uid):
        self.calls.append(("delete", ns, uid))
        del self.store[ns][uid]


@pytest.fixture
def mgr(tmp_path):
    client = FakeClient()
    return UiComponentManager(client, UiHistory(str(tmp_path)), lambda n: n in {"pv_power", "echo_volume"})


def test_references():
    import yaml
    c = yaml.safe_load(PAGE_YAML)
    assert referenced_items(c) == {"pv_power", "pv_consumption", "echo_volume"}
    assert referenced_widgets(c) == {"echo_card"}


def test_props_placeholders_are_not_items():
    c = {"component": "f7-card", "config": {"item": "=props.item"},
         "slots": {"default": [{"component": "oh-label", "config": {"text": "=items[props.item].state"}}]}}
    assert referenced_items(c) == set()


def test_create_reports_unknown_items(mgr):
    r = mgr.write("page", "energy", PAGE_YAML, "new")
    assert r["created"] and r["changed"]
    assert r["warnings"] == ["unknown Items: pv_consumption"]
    assert mgr.client.calls == [("create", "ui:page", "energy")]


def test_update_with_sha_keeps_backup_and_restore(mgr):
    mgr.write("page", "energy", PAGE_YAML)
    read = mgr.read("page", "energy")
    assert "component: oh-layout-page" in read["content"] and "timestamp" not in read["content"]
    changed = read["content"].replace("label: Energie", "label: Energie & PV")
    r = mgr.write("page", "energy", changed, read["sha256"])
    assert r["backup"] and not r["created"]
    versions = mgr.list_history("page", "energy")["versions"]
    assert len(versions) == 1 and versions[0]["label"] == "Energie"
    mgr.restore("page", "energy", versions[0]["backup"])
    assert mgr.client.store["ui:page"]["energy"]["config"]["label"] == "Energie"


def test_stale_sha_and_new_conflict(mgr):
    mgr.write("page", "energy", PAGE_YAML)
    with pytest.raises(UiComponentError, match="changed in the meantime"):
        mgr.write("page", "energy", PAGE_YAML.replace("Energie", "X"), "0" * 64)
    with pytest.raises(UiComponentError, match="already exists"):
        mgr.write("page", "energy", PAGE_YAML, "new")


def test_unchanged_and_dry_run(mgr):
    mgr.write("page", "energy", PAGE_YAML)
    assert mgr.write("page", "energy", PAGE_YAML)["changed"] is False
    r = mgr.write("page", "energy2", PAGE_YAML.replace("uid: energy", "uid: energy2"), dry_run=True)
    assert r["dry_run"] and "energy2" not in mgr.client.store["ui:page"]


@pytest.mark.parametrize("content,match", [
    ("uid: other\ncomponent: oh-layout-page", "does not match"),
    ("uid: energy\ncomponent: f7-card", "page component"),
    ("uid: energy\nconfig: {}", "root 'component'"),
    ("- a\n- b", "mapping"),
    ("uid: energy\ncomponent: oh-layout-page\nslots: []", "slots"),
    ("uid: [unclosed", "not valid"),
])
def test_invalid_content(mgr, content, match):
    with pytest.raises(UiComponentError, match=match):
        mgr.write("page", "energy", content)


def test_invalid_uid_and_kind(mgr):
    with pytest.raises(UiComponentError, match="uid may only"):
        mgr.write("widget", "bad uid", "component: f7-card")
    with pytest.raises(UiComponentError, match="kind"):
        mgr.list("sitemap")


def test_delete_keeps_backup(mgr):
    mgr.write("widget", "w1", "component: f7-card\nconfig:\n  title: Test")
    r = mgr.delete("widget", "w1")
    assert r["deleted"] and r["backup"]
    assert mgr.list_history("widget", "w1")["versions"][0]["sha256"] == sha256_of(
        {"uid": "w1", "component": "f7-card", "config": {"title": "Test"}})
