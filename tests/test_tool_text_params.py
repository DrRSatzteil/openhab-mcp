"""FastMCP json.loads() string arguments unless the parameter is annotated exactly as `str`.

Free-text parameters that may contain JSON (component JSON, package.json, ...) must therefore
be plain `str`, or a JSON content string arrives as a dict and fails validation.
"""
import asyncio

import pytest

import openhab_mcp.openhab_mcp_server as srv


@pytest.mark.parametrize("tool", ["manage_ui_components", "manage_js_libraries"])
def test_content_is_not_json_preparsed(tool):
    meta = srv.mcp._tool_manager.get_tool(tool).fn_metadata
    parsed = meta.pre_parse_json({"content": '{"uid": "x", "component": "f7-card"}'})
    assert parsed["content"] == '{"uid": "x", "component": "f7-card"}'


def test_content_still_optional():
    meta = srv.mcp._tool_manager.get_tool("manage_ui_components").fn_metadata
    args = meta.arg_model.model_validate({"action": "list"})
    assert args.content is None
