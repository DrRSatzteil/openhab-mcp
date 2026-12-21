"""Shared JavaScript libraries for openHAB JS Scripting.

openHAB rules written in JavaScript can load CommonJS modules with ``require()`` from
``$OPENHAB_CONF/automation/js/node_modules``. This module gives the MCP server read and
write access to that directory, so that shared libraries (one directory per library,
e.g. ``node_modules/echo``) can be maintained without copying files onto the host.

Safety limits:

* every path is resolved relative to the configured root and must stay inside it
  (no ``..``, no absolute paths, no symlinks anywhere on the way);
* only text files with an allowed extension can be written, up to ``MAX_FILE_BYTES``;
* protected packages (by default ``openhab``, the openhab-js library itself when it was
  installed with npm, and every scoped ``@...`` package) cannot be changed;
* before a file is overwritten or deleted, its previous content is copied to
  ``<root>/.mcp-history/<library>/<file>.<timestamp>`` so a change can be undone;
* writes can be made conditional on the SHA-256 of the current content, so a file that
  was changed in the meantime is not overwritten blindly.

The root is configured with the ``OPENHAB_JS_LIB_PATH`` environment variable.
"""

import hashlib
import os
import stat
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

ALLOWED_EXTENSIONS = {".js", ".mjs", ".cjs", ".json", ".md"}
MAX_FILE_BYTES = 256 * 1024
MAX_READ_BYTES = 1024 * 1024
HISTORY_DIR = ".mcp-history"
DEFAULT_PROTECTED = ("openhab",)


class JsLibError(ValueError):
    """A request that is not allowed or cannot be fulfilled."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class JsLibraryStore:
    def __init__(self, root: str, protected: Optional[List[str]] = None):
        self.root = Path(root).resolve()
        self.protected = set(protected if protected is not None else DEFAULT_PROTECTED)

    # ------------------------------------------------------------------ paths

    def _relative(self, path: str) -> PurePosixPath:
        if not path or not path.strip():
            raise JsLibError("path is required, e.g. 'echo/index.js'")
        raw = path.strip().replace("\\", "/")
        if raw.startswith("/"):
            raise JsLibError("path must be relative to the library root, e.g. 'echo/index.js'")
        # check the raw segments: PurePosixPath would silently drop '.' and empty segments
        if any(part in ("", ".", "..") for part in raw.split("/")):
            raise JsLibError("path must not contain empty, '.' or '..' segments")
        rel = PurePosixPath(raw)
        if rel.parts[0] == HISTORY_DIR:
            raise JsLibError(f"'{HISTORY_DIR}' is managed by the server")
        return rel

    def _resolve(self, rel: PurePosixPath) -> Path:
        """Returns the absolute path; rejects symlinks on the way and paths outside the root."""
        current = self.root
        for part in rel.parts:
            current = current / part
            if current.is_symlink():
                raise JsLibError(f"symlinks are not allowed: {current.relative_to(self.root)}")
        resolved = current.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise JsLibError("path leaves the library root")
        return resolved

    def _check_writable(self, rel: PurePosixPath) -> None:
        if len(rel.parts) < 2:
            raise JsLibError("files must be inside a library directory, e.g. 'mylib/index.js'")
        library = rel.parts[0]
        if library.startswith("@") or library in self.protected:
            raise JsLibError(f"library '{library}' is protected and cannot be changed")
        if rel.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise JsLibError(
                f"extension '{rel.suffix}' not allowed; allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            )

    # ---------------------------------------------------------------- history

    def _backup(self, rel: PurePosixPath, target: Path) -> Optional[str]:
        if not target.exists():
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_rel = PurePosixPath(HISTORY_DIR, *rel.parts[:-1], f"{rel.name}.{stamp}")
        backup = self.root / backup_rel
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(target.read_bytes())
        return str(backup_rel)

    def _adopt_owner(self, path: Path, reference: Path) -> None:
        """Gives a new file or directory the owner of its parent (when running as root)."""
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            st = reference.stat()
            try:
                os.chown(path, st.st_uid, st.st_gid)
            except OSError:
                pass

    # ------------------------------------------------------------------ tools

    def list_libraries(self) -> Dict[str, Any]:
        if not self.root.is_dir():
            raise JsLibError(f"library root {self.root} does not exist")
        libraries = []
        for entry in sorted(self.root.iterdir()):
            if entry.name == HISTORY_DIR or entry.name.startswith(".") or not entry.is_dir() or entry.is_symlink():
                continue
            files = []
            for f in sorted(entry.rglob("*")):
                if f.is_symlink() or not f.is_file() or "node_modules" in f.relative_to(entry).parts[:-1]:
                    continue
                st = f.stat()
                files.append({
                    "path": str(PurePosixPath(*f.relative_to(self.root).parts)),
                    "size": st.st_size,
                    "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
                })
            protected = entry.name.startswith("@") or entry.name in self.protected
            libraries.append({
                "name": entry.name,
                "protected": protected,
                "file_count": len(files),
                # protected packages (npm installs) can be huge; only list our own files
                "files": [] if protected else files,
            })
        return {"root": str(self.root), "libraries": libraries}

    def read_file(self, path: str) -> Dict[str, Any]:
        rel = self._relative(path)
        target = self._resolve(rel)
        if not target.is_file():
            raise JsLibError(f"file not found: {rel}")
        data = target.read_bytes()
        if len(data) > MAX_READ_BYTES:
            raise JsLibError(f"file is larger than {MAX_READ_BYTES} bytes")
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            raise JsLibError("file is not UTF-8 text")
        return {"path": str(rel), "sha256": _sha256(data), "size": len(data), "content": content}

    def write_file(self, path: str, content: str, expected_sha256: Optional[str] = None) -> Dict[str, Any]:
        rel = self._relative(path)
        self._check_writable(rel)
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise JsLibError(f"content is larger than {MAX_FILE_BYTES} bytes")
        target = self._resolve(rel)
        if target.exists() and not target.is_file():
            raise JsLibError(f"{rel} exists and is not a file")

        existing = target.read_bytes() if target.exists() else None
        current_sha = _sha256(existing) if existing is not None else None
        if expected_sha256 is not None:
            wanted = expected_sha256.strip().lower()
            if wanted in ("", "new"):
                if existing is not None:
                    raise JsLibError(f"{rel} already exists (sha256 {current_sha}); pass its sha256 to overwrite")
            elif wanted != current_sha:
                raise JsLibError(
                    f"{rel} was changed in the meantime: expected sha256 {wanted}, found "
                    f"{current_sha or 'no file'}; read it again before writing"
                )
        if existing == data:
            return {"path": str(rel), "sha256": current_sha, "changed": False, "created": False}

        # create missing directories with the owner of the nearest existing parent
        missing = []
        parent = target.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for d in reversed(missing):
            d.mkdir()
            self._adopt_owner(d, d.parent)

        backup = self._backup(rel, target)
        tmp = target.with_name(f".{target.name}.mcp-tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
        self._adopt_owner(tmp, target if existing is not None else target.parent)
        os.replace(tmp, target)
        return {
            "path": str(rel),
            "sha256": _sha256(data),
            "previous_sha256": current_sha,
            "changed": True,
            "created": existing is None,
            "backup": backup,
        }

    def delete_file(self, path: str, expected_sha256: Optional[str] = None) -> Dict[str, Any]:
        rel = self._relative(path)
        self._check_writable(rel)
        target = self._resolve(rel)
        if not target.is_file():
            raise JsLibError(f"file not found: {rel}")
        current_sha = _sha256(target.read_bytes())
        if expected_sha256 is not None and expected_sha256.strip().lower() != current_sha:
            raise JsLibError(f"{rel} was changed in the meantime (sha256 {current_sha}); read it again first")
        backup = self._backup(rel, target)
        target.unlink()
        # remove directories that became empty, up to the library root
        parent = target.parent
        while parent != self.root and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
        return {"path": str(rel), "deleted": True, "backup": backup}

    def list_history(self, path: str) -> Dict[str, Any]:
        rel = self._relative(path)
        folder = self.root / HISTORY_DIR / PurePosixPath(*rel.parts[:-1])
        versions = []
        if folder.is_dir():
            for f in sorted(folder.glob(f"{rel.name}.*"), reverse=True):
                data = f.read_bytes()
                versions.append({
                    "backup": str(PurePosixPath(*f.relative_to(self.root).parts)),
                    "sha256": _sha256(data),
                    "size": len(data),
                })
        return {"path": str(rel), "versions": versions}

    def restore(self, path: str, backup: str) -> Dict[str, Any]:
        rel = self._relative(path)
        backup_rel = PurePosixPath(backup.strip())
        expected_prefix = PurePosixPath(HISTORY_DIR, *rel.parts[:-1])
        if backup_rel.parent != expected_prefix or not backup_rel.name.startswith(rel.name + "."):
            raise JsLibError(f"{backup} is not a backup of {rel}")
        source = (self.root / backup_rel).resolve()
        if self.root not in source.parents or not source.is_file():
            raise JsLibError(f"backup not found: {backup}")
        return self.write_file(str(rel), source.read_bytes().decode("utf-8"))
