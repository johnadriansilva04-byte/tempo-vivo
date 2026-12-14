"""Work/leisure/dev/automation mode routing."""

import pytest

import work_mode


@pytest.fixture(autouse=True)
def reset_pending():
    work_mode._pending_mode = None
    work_mode._pending_since = 0.0
    yield
    work_mode._pending_mode = None
    work_mode._pending_since = 0.0


def test_programming_mode_lists_dev_catalog():
    reply = work_mode.handle("modo programação")
    assert reply is not None
    assert "programação" in reply
    assert "GitHub" in reply and "MDN" in reply
    assert work_mode.is_pending()


def test_automation_mode_lists_flow_catalog():
    reply = work_mode.handle("modo automação")
    assert reply is not None
    assert "automação" in reply
    assert "n8n" in reply and "Zapier" in reply
    assert work_mode.is_pending()


def test_dev_mode_opens_picked_sites(monkeypatch):
    opened = []
    monkeypatch.setattr(work_mode, "_open_staggered", lambda urls: opened.extend(urls))
    reply = work_mode.handle("modo programação, github e mdn")
    assert reply is not None
    assert "GitHub" in reply and "MDN" in reply
    assert opened == ["https://github.com", "https://developer.mozilla.org/pt-BR/"]
    assert not work_mode.is_pending()


def test_automation_mode_opens_picked_sites(monkeypatch):
    opened = []
    monkeypatch.setattr(work_mode, "_open_staggered", lambda urls: opened.extend(urls))
    reply = work_mode.handle("modo automação, n8n e zapier")
    assert reply is not None
    assert opened == ["https://app.n8n.cloud", "https://zapier.com"]
    assert not work_mode.is_pending()


def test_rushed_speech_survives_misheard_names(monkeypatch):
    opened = []
    monkeypatch.setattr(work_mode, "_open_staggered", lambda urls: opened.extend(urls))
    reply = work_mode.handle(
        "modo programação GitHub orkfro MDN entendeu? Versel daí ele sabe"
    )
    assert reply is not None
    assert opened == [
        "https://github.com",
        "https://stackoverflow.com",
        "https://developer.mozilla.org/pt-BR/",
        "https://vercel.com",
    ]
    assert not work_mode.is_pending()
