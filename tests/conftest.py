"""Wspólna konfiguracja testów.

Testy nie wymagają Home Assistanta: sprawdzają warstwę parsowania i reguły
modelu danych (moduły `api`, `const`, `decode`).
"""
from __future__ import annotations

import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"

# `bero` rejestrujemy jako lekki, pusty pakiet ze ścieżką do integracji. Dzięki temu
# `import bero.decode` wczytuje tylko `decode.py`, a względne importy
# (`from .const import ...`) działają — bez wykonania `bero/__init__.py`, które
# wymaga zainstalowanego Home Assistant (w CI go nie ma).
BERO_DIR = ROOT / "custom_components" / "bero"
if "bero" not in sys.modules:
    _package = types.ModuleType("bero")
    _package.__path__ = [str(BERO_DIR)]
    _package.__package__ = "bero"
    sys.modules["bero"] = _package


@pytest.fixture(scope="session")
def sync_text() -> str:
    """Zrzut syncvalues.cgi z danymi przykładowymi."""
    return (FIXTURES / "syncvalues.txt").read_text(encoding="utf-8")
