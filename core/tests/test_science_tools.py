"""Offline tests for the science tools' pure math/formatting paths."""

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if "tools" not in sys.modules:
    pkg = types.ModuleType("tools")
    pkg.__path__ = [str(ROOT / "tools")]
    pkg.__package__ = "tools"
    sys.modules["tools"] = pkg

_spec = importlib.util.spec_from_file_location("tools.science", ROOT / "tools" / "science.py")
science = importlib.util.module_from_spec(_spec)
sys.modules["tools.science"] = science
_spec.loader.exec_module(science)


def test_convert_km_to_miles():
    result = asyncio.run(
        science.ConvertUnitsTool().run(value=10, from_unit="km", to_unit="milhas")
    )
    assert result["ok"] is True
    assert round(result["data"]["result"], 3) == 6.214


def test_convert_celsius_to_fahrenheit():
    result = asyncio.run(
        science.ConvertUnitsTool().run(value=30, from_unit="celsius", to_unit="fahrenheit")
    )
    assert result["ok"] is True
    assert result["data"]["result"] == 86


def test_convert_rejects_incompatible_units():
    result = asyncio.run(
        science.ConvertUnitsTool().run(value=1, from_unit="km", to_unit="kg")
    )
    assert result["ok"] is False


def test_calculate_root_and_power():
    result = asyncio.run(
        science.CalculateTool().run(expression="raiz de 9 + 2^3")
    )
    assert result["ok"] is True
    assert result["data"]["result"] == 11


def test_calculate_rejects_code():
    result = asyncio.run(
        science.CalculateTool().run(expression="__import__('os').system('echo x')")
    )
    assert result["ok"] is False


def test_rebuild_openalex_abstract():
    index = {"um": [0], "teste": [1], "científico": [2]}
    assert science._abstract_from_openalex(index) == "um teste científico"
