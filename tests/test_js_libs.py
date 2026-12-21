import os

import pytest

from openhab_mcp.js_libs import HISTORY_DIR, JsLibError, JsLibraryStore


@pytest.fixture
def store(tmp_path):
    (tmp_path / "echo").mkdir()
    (tmp_path / "echo" / "index.js").write_text("module.exports = 1;\n")
    (tmp_path / "openhab").mkdir()
    (tmp_path / "openhab" / "index.js").write_text("// openhab-js\n")
    return JsLibraryStore(str(tmp_path))


def test_list_hides_protected_files(store):
    libs = {lib["name"]: lib for lib in store.list_libraries()["libraries"]}
    assert libs["echo"]["files"][0]["path"] == "echo/index.js"
    assert libs["openhab"]["protected"] is True
    assert libs["openhab"]["files"] == []


def test_read_returns_sha(store):
    r = store.read_file("echo/index.js")
    assert r["content"] == "module.exports = 1;\n"
    assert len(r["sha256"]) == 64


def test_write_with_matching_sha_keeps_backup(store, tmp_path):
    sha = store.read_file("echo/index.js")["sha256"]
    r = store.write_file("echo/index.js", "module.exports = 2;\n", sha)
    assert r["changed"] and not r["created"]
    assert (tmp_path / "echo" / "index.js").read_text() == "module.exports = 2;\n"
    assert r["backup"].startswith(HISTORY_DIR + "/echo/index.js.")
    assert (tmp_path / r["backup"]).read_text() == "module.exports = 1;\n"
    assert oct(os.stat(tmp_path / "echo" / "index.js").st_mode & 0o777) == "0o644"


def test_write_with_stale_sha_fails(store):
    with pytest.raises(JsLibError, match="changed in the meantime"):
        store.write_file("echo/index.js", "x", "0" * 64)


def test_write_new_only_creates(store, tmp_path):
    r = store.write_file("helpers/lib/time.js", "exports.a = 1;\n", "new")
    assert r["created"]
    assert (tmp_path / "helpers" / "lib" / "time.js").exists()
    with pytest.raises(JsLibError, match="already exists"):
        store.write_file("helpers/lib/time.js", "x", "new")


def test_unchanged_content_is_not_written(store):
    r = store.write_file("echo/index.js", "module.exports = 1;\n")
    assert r["changed"] is False


@pytest.mark.parametrize("path", ["../etc/passwd.js", "/etc/x.js", "echo/../../x.js", "echo/./x.js", ""])
def test_rejects_unsafe_paths(store, path):
    with pytest.raises(JsLibError):
        store.write_file(path, "x")


def test_rejects_symlink(store, tmp_path):
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    (tmp_path / "evil").symlink_to(outside)
    with pytest.raises(JsLibError, match="symlink"):
        store.write_file("evil/x.js", "x")


@pytest.mark.parametrize("path", ["openhab/index.js", "@scope/pkg/index.js", "echo/run.sh", "top.js",
                                  HISTORY_DIR + "/echo/index.js.1"])
def test_rejects_protected_and_disallowed(store, path):
    with pytest.raises(JsLibError):
        store.write_file(path, "x")


def test_rejects_large_content(store):
    with pytest.raises(JsLibError, match="larger"):
        store.write_file("echo/big.js", "x" * (256 * 1024 + 1))


def test_delete_removes_empty_dirs_and_keeps_backup(store, tmp_path):
    store.write_file("tmp/a.js", "1")
    r = store.delete_file("tmp/a.js")
    assert r["deleted"] and r["backup"]
    assert not (tmp_path / "tmp").exists()


def test_history_and_restore(store, tmp_path):
    store.write_file("echo/index.js", "v2")
    store.write_file("echo/index.js", "v3")
    versions = store.list_history("echo/index.js")["versions"]
    assert len(versions) == 2
    oldest = versions[-1]["backup"]
    store.restore("echo/index.js", oldest)
    assert (tmp_path / "echo" / "index.js").read_text() == "module.exports = 1;\n"
    with pytest.raises(JsLibError):
        store.restore("echo/index.js", HISTORY_DIR + "/other/index.js.1")
