"""Deterministic help/capability replies."""

import pytest

from capabilities import handle, is_help_request


@pytest.mark.parametrize(
    "text",
    [
        "o que você sabe fazer?",
        "quais comandos",
        "me ajuda",
        "lista de comandos",
        "comandos de programação",
        "comandos de automação",
        "comandos de ciência",
        "comandos científicos",
        "comandos de voz",
    ],
)
def test_help_requests_are_answered(text):
    reply = handle(text)
    assert reply
    assert "Pracinha" in reply or "Kit" in reply or "voz" in reply.lower()


def test_normal_request_falls_through():
    assert is_help_request("me ajuda a criar uma pasta") is False
    assert handle("me ajuda a criar uma pasta") is None


def test_programming_help_lists_dev_kit():
    reply = handle("comandos de programação")
    assert "VSCode" in reply
    assert "GitHub" in reply
    assert "terminal" in reply


def test_automation_help_lists_flow_kit():
    reply = handle("comandos de automação")
    assert "n8n" in reply
    assert "Zapier" in reply
    assert "GitHub Actions" in reply


def test_science_help_lists_research_kit():
    reply = handle("comandos de ciência")
    assert "OpenAlex" in reply
    assert "terremotos" in reply
    assert "ISS" in reply
