"""Main UI pages and widgets (UI components) with backups and basic validation.

openHAB stores Main UI pages in the component namespace ``ui:page`` and personal
widgets in ``ui:widget``. Both are plain component trees (``uid``, ``component``,
``config``, ``slots``, ...) that the REST API reads and writes as JSON; the Main UI
code tab shows the same structure as YAML. This module reads and writes them as
YAML (or JSON), keeps a backup of every version it replaces or deletes, and checks
the referenced Items and widgets before writing.

Backups live outside openHAB in ``<history_root>/<namespace>/<uid>/<timestamp>.json``
(``UI_HISTORY_PATH``, default ``ui_history`` in the working directory).
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set

import yaml

NAMESPACES = {"page": "ui:page", "widget": "ui:widget"}
# set by openHAB (save time, file- vs. UI-managed); not part of the content
VOLATILE_KEYS = ("timestamp", "editable")
UID_PATTERN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,127}$")
# Item references inside widget expressions: items.Name, items['Name'], items["Name"]
ITEM_EXPRESSION = re.compile(r"""items(?:\.([A-Za-z0-9_]+)|\[\s*['"]([A-Za-z0-9_]+)['"]\s*\])""")
# config keys that hold Item names
ITEM_KEYS = {"item", "items", "toggleItem", "actionItem", "stateItem", "badgeItem"}


class UiComponentError(ValueError):
    """A request that is not allowed or cannot be fulfilled."""


def namespace_of(kind: str) -> str:
    ns = NAMESPACES.get((kind or "").strip().lower())
    if not ns:
        raise UiComponentError(f"kind must be one of: {', '.join(NAMESPACES)}")
    return ns


def content_of(component: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in component.items() if k not in VOLATILE_KEYS}


def sha256_of(component: Dict[str, Any]) -> str:
    canonical = json.dumps(content_of(component), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def to_yaml(component: Dict[str, Any]) -> str:
    return yaml.safe_dump(content_of(component), sort_keys=False, allow_unicode=True, width=120)


def parse(content: str) -> Dict[str, Any]:
    """Parses YAML or JSON (JSON is valid YAML) into a component dict."""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as e:
        raise UiComponentError(f"content is not valid YAML/JSON: {e}")
    if not isinstance(data, dict):
        raise UiComponentError("content must be a mapping with at least 'uid' and 'component'")
    return data


def _walk(node: Any) -> Iterable[Any]:
    yield node
    if isinstance(node, dict):
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def referenced_items(component: Dict[str, Any]) -> Set[str]:
    names: Set[str] = set()
    for node in _walk(component):
        if isinstance(node, dict):
            config = node.get("config")
            if isinstance(config, dict):
                for key, value in config.items():
                    if key in ITEM_KEYS and isinstance(value, str) and value and not value.startswith("="):
                        names.add(value)
                    elif key in ITEM_KEYS and isinstance(value, list):
                        names.update(v for v in value if isinstance(v, str) and v and not v.startswith("="))
        elif isinstance(node, str) and "items" in node:
            for m in ITEM_EXPRESSION.finditer(node):
                names.add(m.group(1) or m.group(2))
    # widget props (e.g. props.item) are placeholders, not Items
    return {n for n in names if not n.startswith("props.")}


def referenced_widgets(component: Dict[str, Any]) -> Set[str]:
    return {
        node["component"][len("widget:"):]
        for node in _walk(component)
        if isinstance(node, dict) and isinstance(node.get("component"), str)
        and node["component"].startswith("widget:")
    }


def validate(kind: str, component: Dict[str, Any], uid: str) -> None:
    if component.get("uid") not in (None, uid):
        raise UiComponentError(f"content uid '{component.get('uid')}' does not match uid '{uid}'")
    if not UID_PATTERN.match(uid):
        raise UiComponentError("uid may only contain letters, digits, '_' and '-' (max 128)")
    root = component.get("component")
    if not isinstance(root, str) or not root:
        raise UiComponentError("content needs a root 'component', e.g. 'oh-layout-page' or 'f7-card'")
    if kind == "page" and not (root.startswith("oh-") and root.endswith("-page")):
        raise UiComponentError(
            f"a page needs a page component (oh-layout-page, oh-tabs-page, oh-map-page, oh-plan-page, "
            f"oh-chart-page), not '{root}'"
        )
    for key in ("config", "props"):
        if key in component and not isinstance(component[key], dict):
            raise UiComponentError(f"'{key}' must be a mapping")
    if "slots" in component and not isinstance(component["slots"], dict):
        raise UiComponentError("'slots' must be a mapping of slot name -> list of components")


class UiHistory:
    def __init__(self, root: str):
        self.root = Path(root)

    def _folder(self, namespace: str, uid: str) -> Path:
        return self.root / namespace.replace(":", "_") / uid

    def save(self, namespace: str, component: Dict[str, Any]) -> str:
        folder = self._folder(namespace, component["uid"])
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = folder / f"{stamp}.json"
        path.write_text(json.dumps(component, ensure_ascii=False, indent=1), encoding="utf-8")
        return stamp

    def list(self, namespace: str, uid: str) -> List[Dict[str, Any]]:
        folder = self._folder(namespace, uid)
        if not folder.is_dir():
            return []
        out = []
        for f in sorted(folder.glob("*.json"), reverse=True):
            data = json.loads(f.read_text(encoding="utf-8"))
            out.append({"backup": f.stem, "sha256": sha256_of(data), "label": _label(data)})
        return out

    def load(self, namespace: str, uid: str, backup: str) -> Dict[str, Any]:
        if not re.fullmatch(r"\d{8}T\d{12}Z", backup or ""):
            raise UiComponentError("backup must be a timestamp from history, e.g. 20261222T170000123456Z")
        path = self._folder(namespace, uid) / f"{backup}.json"
        if not path.is_file():
            raise UiComponentError(f"backup {backup} of {uid} not found")
        return json.loads(path.read_text(encoding="utf-8"))


def _label(component: Dict[str, Any]) -> Optional[str]:
    config = component.get("config") or {}
    return config.get("label") if isinstance(config, dict) else None


class UiComponentManager:
    """Operations behind the manage_ui_components tool.

    ``client`` needs get_ui_components, get_ui_component, create_ui_component,
    put_ui_component and delete_ui_component; ``item_exists`` checks an Item name.
    """

    def __init__(self, client: Any, history: UiHistory, item_exists: Callable[[str], bool]):
        self.client = client
        self.history = history
        self.item_exists = item_exists

    def list(self, kind: str) -> Dict[str, Any]:
        ns = namespace_of(kind)
        entries = []
        for c in self.client.get_ui_components(ns):
            config = c.get("config") or {}
            entry = {
                "uid": c.get("uid"),
                "component": c.get("component"),
                "label": config.get("label") if isinstance(config, dict) else None,
                "tags": c.get("tags") or [],
                "timestamp": c.get("timestamp"),
            }
            if kind == "page" and isinstance(config, dict):
                entry["sidebar"] = bool(config.get("sidebar"))
                entry["order"] = config.get("order")
            entries.append(entry)
        return {"kind": kind, "count": len(entries), "components": entries}

    def read(self, kind: str, uid: str, fmt: str = "yaml") -> Dict[str, Any]:
        ns = namespace_of(kind)
        current = self.client.get_ui_component(ns, uid)
        if current is None:
            raise UiComponentError(f"{kind} '{uid}' not found")
        result: Dict[str, Any] = {"kind": kind, "uid": uid, "sha256": sha256_of(current),
                                  "timestamp": current.get("timestamp")}
        if fmt == "json":
            result["content"] = content_of(current)
        else:
            result["content"] = to_yaml(current)
        return result

    def check(self, component: Dict[str, Any]) -> List[str]:
        warnings = []
        missing_items = sorted(n for n in referenced_items(component) if not self.item_exists(n))
        if missing_items:
            warnings.append("unknown Items: " + ", ".join(missing_items))
        widgets = referenced_widgets(component)
        if widgets:
            known = {w.get("uid") for w in self.client.get_ui_components("ui:widget")}
            missing_widgets = sorted(w for w in widgets if w not in known)
            if missing_widgets:
                warnings.append("unknown personal widgets: " + ", ".join(missing_widgets))
        return warnings

    def write(self, kind: str, uid: str, content: str, expected_sha256: Optional[str] = None,
              dry_run: bool = False) -> Dict[str, Any]:
        ns = namespace_of(kind)
        component = parse(content)
        validate(kind, component, uid)
        component["uid"] = uid
        component = content_of(component)
        warnings = self.check(component)

        current = self.client.get_ui_component(ns, uid)
        current_sha = sha256_of(current) if current is not None else None
        if expected_sha256 is not None:
            wanted = expected_sha256.strip().lower()
            if wanted in ("", "new"):
                if current is not None:
                    raise UiComponentError(f"{kind} '{uid}' already exists (sha256 {current_sha}); "
                                           "pass its sha256 to replace it")
            elif wanted != current_sha:
                raise UiComponentError(f"{kind} '{uid}' was changed in the meantime: expected sha256 {wanted}, "
                                       f"found {current_sha or 'nothing'}; read it again before writing")
        new_sha = sha256_of(component)
        result: Dict[str, Any] = {"kind": kind, "uid": uid, "sha256": new_sha, "previous_sha256": current_sha,
                                  "created": current is None, "warnings": warnings}
        if current_sha == new_sha:
            result["changed"] = False
            return result
        if dry_run:
            result.update({"changed": True, "dry_run": True})
            return result
        if current is not None:
            result["backup"] = self.history.save(ns, current)
            self.client.put_ui_component(ns, uid, component)
        else:
            self.client.create_ui_component(ns, component)
        result["changed"] = True
        # openHAB fills in defaults (e.g. empty props/tags); report the hash of what is stored now
        stored = self.client.get_ui_component(ns, uid)
        if stored is not None:
            result["sha256"] = sha256_of(stored)
        return result

    def delete(self, kind: str, uid: str, expected_sha256: Optional[str] = None) -> Dict[str, Any]:
        ns = namespace_of(kind)
        current = self.client.get_ui_component(ns, uid)
        if current is None:
            raise UiComponentError(f"{kind} '{uid}' not found")
        current_sha = sha256_of(current)
        if expected_sha256 is not None and expected_sha256.strip().lower() != current_sha:
            raise UiComponentError(f"{kind} '{uid}' was changed in the meantime (sha256 {current_sha})")
        backup = self.history.save(ns, current)
        self.client.delete_ui_component(ns, uid)
        return {"kind": kind, "uid": uid, "deleted": True, "backup": backup}

    def list_history(self, kind: str, uid: str) -> Dict[str, Any]:
        return {"kind": kind, "uid": uid, "versions": self.history.list(namespace_of(kind), uid)}

    def restore(self, kind: str, uid: str, backup: str) -> Dict[str, Any]:
        ns = namespace_of(kind)
        component = self.history.load(ns, uid, backup)
        return self.write(kind, uid, json.dumps(content_of(component), ensure_ascii=False))
