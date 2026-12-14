"""Fast-path command coverage (no LLM)."""

import pytest

from direct_commands import match_direct_command


@pytest.mark.parametrize(
    "text,tool,args",
    [
        ("Pracinha, que horas são?", "get_time", {}),
        ("que dia é hoje", "get_time", {}),
        ("volume em 50", "set_volume", {"level": 50}),
        ("coloca o volume em 70", "set_volume", {"level": 70}),
        ("volume no máximo", "set_volume", {"level": 100}),
        ("aumenta o volume", "adjust_volume", {"delta": 10}),
        ("diminui o volume em 15", "adjust_volume", {"delta": -15}),
        ("qual o volume", "get_volume", {}),
        ("silencia o som", "mute_volume", {"mute": True}),
        ("tira o mudo", "mute_volume", {"mute": False}),
        ("próxima música", "media_next", {}),
        ("volta a música", "media_prev", {}),
        ("pausa a música", "media_play_pause", {}),
        ("tira um print", "save_screenshot", {}),
        ("print da tela", "save_screenshot", {}),
        ("screenshot", "save_screenshot", {}),
        ("status do sistema", "system_stats", {}),
        ("como tá o PC", "system_stats", {}),
        ("abre o bloco de notas", "open_app", {"app_name_or_path": "notepad"}),
        ("quais apps estão abertos", "list_running_apps", {"visible_windows_only": True, "max_results": 30}),
        ("o que tá aberto", "list_running_apps", {"visible_windows_only": True, "max_results": 30}),
        ("qual janela tá aberta", "get_active_window", {}),
        ("em que app eu tô", "get_active_window", {}),
        ("abre o vscode", "open_app", {"app_name_or_path": "code"}),
        ("abre o terminal", "open_app", {"app_name_or_path": "wt"}),
        ("abre o powershell", "open_app", {"app_name_or_path": "powershell"}),
        ("abre o cmd", "open_app", {"app_name_or_path": "cmd"}),
        ("abre o cursor", "open_app", {"app_name_or_path": "cursor"}),
        ("abre o docker", "open_app", {"app_name_or_path": "docker desktop"}),
        ("abre o n8n", "open_url_default_browser", {"url": "https://app.n8n.cloud"}),
        ("abre o zapier", "open_url_default_browser", {"url": "https://zapier.com"}),
        ("abre o github actions", "open_url_default_browser", {"url": "https://github.com/features/actions"}),
        ("abre o stack overflow", "open_url_default_browser", {"url": "https://stackoverflow.com"}),
        ("abre o versel", "open_url_default_browser", {"url": "https://vercel.com"}),
        ("abre o stackover", "open_url_default_browser", {"url": "https://stackoverflow.com"}),
        ("abre o zapi", "open_url_default_browser", {"url": "https://zapier.com"}),
        ("abre o gerenciador de tarefas", "open_app", {"app_name_or_path": "taskmgr"}),
        ("minimiza tudo", "press_hotkey", {"hotkey": "win+d"}),
        ("mostra a área de trabalho", "press_hotkey", {"hotkey": "win+d"}),
        ("clima em São Paulo", "get_weather", {"city": "sao paulo"}),
        ("como tá o tempo em Recife", "get_weather", {"city": "recife"}),
        ("pesquisa artigos científicos sobre buracos negros", "search_papers", {"query": "buracos negros", "limit": 3}),
        ("artigos sobre grafeno", "search_papers", {"query": "grafeno", "limit": 3}),
        ("terremotos de hoje", "get_earthquakes", {"period": "day", "min_magnitude": 4.5, "limit": 5}),
        ("onde tá a ISS", "get_iss_location", {}),
        ("clima espacial", "get_space_weather", {}),
        ("tempestade solar", "get_space_weather", {}),
        ("converte 10 km em milhas", "convert_units", {"value": 10.0, "from_unit": "km", "to_unit": "milhas"}),
        ("quanto é 2+2", "calculate", {"expression": "2+2"}),
        ("2+2", "calculate", {"expression": "2+2"}),
    ],
)
def test_direct_commands(text, tool, args):
    cmd = match_direct_command(text)
    assert cmd is not None, text
    assert cmd.tool == tool
    for key, value in args.items():
        assert cmd.args.get(key) == value


def test_conversation_falls_through_to_llm():
    assert match_direct_command("me explica o que é computação quântica") is None
    assert match_direct_command("qual a capital da França") is None
    assert match_direct_command("temperatura da cpu") is None


def test_render_uses_tool_result():
    cmd = match_direct_command("status do sistema")
    reply = cmd.render(
        {
            "ok": True,
            "data": {
                "cpu": {"usage_percent": 12.5},
                "memory": {"percent": 48.0, "free_gb": 8.2},
                "uptime": "3h 10m",
            },
        }
    )
    assert "12.5" in reply and "48.0" in reply and "3h 10m" in reply


def test_render_falls_back_when_tool_fails():
    cmd = match_direct_command("tira um print")
    assert cmd.render({"ok": False, "error": "no display"}) == cmd.reply_fail


def test_render_science_results():
    weather = match_direct_command("clima em São Paulo")
    reply = weather.render({"ok": True, "data": {
        "city": "São Paulo", "temperature": 21.5, "condition": "parcialmente nublado",
        "max": 33.2, "min": 20.8,
    }})
    assert "São Paulo" in reply and "21.5" in reply

    calc = match_direct_command("quanto é 2+2")
    assert calc.render({"ok": True, "data": {"expression": "2+2", "formatted": "4"}}) == "2+2 = 4."
