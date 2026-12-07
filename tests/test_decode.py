"""Testy czystych funkcji pomocniczych (`decode`)."""
from __future__ import annotations

import pytest
from bero.decode import (
    alarm_active,
    alarm_flags,
    build_tbl,
    clean_name,
    decode_tbl,
    describe_tbl,
    holiday_error,
    slugify,
    to_float,
    to_int,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Łazienka", "lazienka"),
        ("Na podwórku", "na_podworku"),
        ("Kotłownia", "kotlownia"),
        ("Pokój 104", "pokoj_104"),
        ("  Kuchnia  ", "kuchnia"),
    ],
)
def test_slugify_pl(raw: str, expected: str) -> None:
    assert slugify(raw) == expected


def test_slugify_empty() -> None:
    assert slugify(None) == "pokoj"
    assert slugify("---") == "pokoj"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Na+podw%C3%B3rku", "Na podwórku"),
        ("HOL", "HOL"),
        (None, ""),
    ],
)
def test_clean_name(raw: str | None, expected: str) -> None:
    assert clean_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [
        ("21.50", None, 21.5),
        ("7", None, 7.0),
        ("", -1.0, -1.0),
        (None, None, None),
        ("abc", None, None),
    ],
)
def test_to_float(raw, default, expected) -> None:
    assert to_float(raw, default) == expected


@pytest.mark.parametrize(
    ("raw", "default", "expected"),
    [("21.9", 0, 21), ("5", 0, 5), ("", 3, 3), (None, 7, 7)],
)
def test_to_int(raw, default, expected) -> None:
    assert to_int(raw, default) == expected


def test_build_tbl_produces_168_hex_chars() -> None:
    assert len(build_tbl(2)) == 168
    assert build_tbl(2) == "a" * 168


def test_decode_tbl_levels() -> None:
    days = decode_tbl(build_tbl(3))
    assert len(days) == 7
    assert all(len(day) == 48 for day in days)
    assert set(days[0]) == {3}


def test_decode_tbl_roundtrip_every_level() -> None:
    for level in range(4):
        days = decode_tbl(build_tbl(level))
        assert all(slot == level for day in days for slot in day)


def test_decode_tbl_sample() -> None:
    # "a" = 0b1010 → najniższy nibble (wcześniejsza półgodzina) = 2, wyższy = 2;
    # półbajty czytamy od końca pary, więc '5','a' daje [1, 1, 2, 2].
    days = decode_tbl("5555a5aa" + "00" * 160)
    assert days[0][:12] == [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2]


def test_decode_tbl_invalid_hex_falls_back_to_zero() -> None:
    days = decode_tbl("zz" * 84)
    assert days[0][:4] == [0, 0, 0, 0]


def test_describe_tbl_single_level() -> None:
    text = describe_tbl(build_tbl(2))
    assert text == "Komfortowa 00:00–24:00"


def test_describe_tbl_empty() -> None:
    assert describe_tbl("") == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", set()),
        (0, set()),
        (None, set()),
        ("1", {"bateria"}),
        ("3", {"bateria", "brak_lacznosci"}),
        ("15", {"bateria", "brak_lacznosci", "blad_czujnika", "blad_wilgotnosci"}),
        # bit 4 nie jest udokumentowany — nie zapala żadnej znanej flagi
        ("16", set()),
    ],
)
def test_alarm_flags(raw: object, expected: set[str]) -> None:
    flags = alarm_flags(raw)
    assert {name for name, on in flags.items() if on} == expected
    assert set(flags) == {"bateria", "brak_lacznosci", "blad_czujnika", "blad_wilgotnosci"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", False),
        (None, False),
        ("", False),
        ("1", True),
        ("8", True),
        ("16", False),  # nieznany bit nie robi alarmu
        ("31", True),
    ],
)
def test_alarm_active(raw: object, expected: bool) -> None:
    assert alarm_active(raw) is expected


@pytest.mark.parametrize(
    ("setting", "value", "start", "stop", "expected"),
    [
        ("holiday_stop", 100, 200, 300, "Data „do” nie może być wcześniejsza niż data „od”."),
        ("holiday_stop", 300, 200, 0, None),
        ("holiday_start", 400, 200, 300, "Data „od” nie może być późniejsza niż data „do”."),
        ("holiday_start", 250, 200, 300, None),
        ("holiday_stop", 300, 200, 300, None),
        ("holiday_start", 200, 0, 0, None),
        ("holiday_stop", 0, 200, 300, None),
    ],
)
def test_holiday_error(setting, value, start, stop, expected):
    """Data „do” nie może być wcześniejsza niż „od”."""
    assert holiday_error(setting, value, start, stop) == expected
