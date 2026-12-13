"""Tool list trimming for Cloudflare (BUG 3)."""

from llm.base import ToolDefinition
from llm.router import CORE_TOOL_NAMES, LLMRouter


def _make_tools():
    names = list(CORE_TOOL_NAMES) + [
        "vision_scroll", "vision_click", "zip_path", "unzip_path",
        "organize_downloads", "create_file_rule", "list_file_rules",
        "delete_file_rule", "view_audit_log", "undo_action",
        "run_powershell", "run_cmd", "fetch_page", "web_search",
        "search_files", "move_path", "copy_path", "rename_path",
        "delete_path", "get_morning_briefing", "lock_pc",
    ]
    return [
        ToolDefinition(name=n, description=n, input_schema={"type": "object", "properties": {}})
        for n in names
    ]


def test_selection_keeps_core_and_adds_web_tools():
    tools = _make_tools()
    selected = LLMRouter.select_tools_for_text(tools, "pesquisa o preço do dólar")
    names = {t.name for t in selected}

    assert "web_search" in names
    assert "fetch_page" in names
    assert "vision_scroll" not in names
    assert len(selected) <= 40


def test_selection_returns_all_when_list_is_small():
    tools = _make_tools()[:10]
    assert LLMRouter.select_tools_for_text(tools, "qualquer coisa") == tools


def test_selection_adds_file_tools_for_file_requests():
    tools = _make_tools()
    names = {t.name for t in LLMRouter.select_tools_for_text(tools, "cria uma pasta no drive D")}
    assert "create_folder" in names
    assert "search_files" in names
