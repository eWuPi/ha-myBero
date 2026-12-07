"""Czyste funkcje pomocnicze: nazwy, liczby, harmonogram.

Bez importów Home Assistant — dzięki temu testuje się je bez uruchamiania HA
(zobacz `tests/`).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import unquote_plus

from .const import ALARM_BITS, ALARM_MASK, TBL_CHARS_PER_DAY

_TRANSLATION = str.maketrans(
    {
        "ą": "a",
        "ć": "c",
        "ę": "e",
        "ł": "l",
        "ń": "n",
        "ó": "o",
        "ś": "s",
        "ź": "z",
        "ż": "z",
    }
)


def slugify(text: str | None) -> str:
    """Zamienia nazwę pokoju na fragment entity_id."""
    value = (text or "").lower().translate(_TRANSLATION)
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    return value or "pokoj"


def clean_name(raw: str | None) -> str:
    """Centralka podaje nazwy w URL-encoding."""
    return unquote_plus(raw or "").strip()


def to_float(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def alarm_flags(value: Any) -> dict[str, bool]:
    """Bity alarmu urządzenia (głowica, czujnik) jako czytelne flagi."""
    number = to_int(value, 0)
    return {name: bool(number & (1 << bit)) for name, bit in ALARM_BITS.items()}


def alarm_active(value: Any) -> bool:
    """Czy którykolwiek znany bit alarmu jest ustawiony."""
    return bool(to_int(value, 0) & ALARM_MASK)


def decode_tbl(hexs: str) -> list[list[int]]:
    """Dekoduje harmonogram: 7 dni × 48 półgodzin, 0=ochrona 1=obniżona 2=komfort 3=komfort+."""
    days: list[list[int]] = []
    for day in range(7):
        chunk = hexs[day * TBL_CHARS_PER_DAY : (day + 1) * TBL_CHARS_PER_DAY]
        slots: list[int] = []
        for index in range(0, len(chunk) - 1, 2):
            first_hour, second_hour = chunk[index + 1], chunk[index]
            for char in (first_hour, second_hour):
                try:
                    nibble = int(char, 16)
                except ValueError:
                    slots.extend([0, 0])
                    continue
                slots.extend([nibble & 3, (nibble >> 2) & 3])
        days.append(slots)
    return days


def describe_tbl(hexs: str) -> str:
    """Czytelny opis harmonogramu (na podstawie poniedziałku, jeśli dni identyczne)."""
    from .const import PRESETS

    try:
        days = decode_tbl(hexs)
    except Exception:
        return hexs[:24]
    if not days or not days[0]:
        return ""
    monday = days[0]
    same = all(day == monday for day in days)
    segments: list[str] = []
    start = 0
    for index in range(1, len(monday) + 1):
        if index == len(monday) or monday[index] != monday[start]:
            level = PRESETS[monday[start]]
            start_time = f"{start // 2:02d}:{'30' if start % 2 else '00'}"
            end_time = f"{index // 2:02d}:{'30' if index % 2 else '00'}"
            segments.append(f"{level.capitalize()} {start_time}–{end_time}")
            start = index
    prefix = "" if same else "PN: "
    return prefix + ", ".join(segments)


def build_tbl(level: int) -> str:
    """Harmonogram na cały tydzień z jednym poziomem."""
    nibble = f"{((level & 3) << 2) | (level & 3):x}"
    return nibble * (7 * TBL_CHARS_PER_DAY)


def holiday_error(setting: str, value: int, start: int, stop: int) -> str | None:
    """Sprawdza kolejność dat urlopu.

    Centralka przyjmie każdy znacznik, więc pilnujemy tego po stronie integracji:
    data końca nie może być wcześniejsza niż data początku.
    """
    if value <= 0 or start <= 0 or stop <= 0:
        return None
    if setting == "holiday_start" and value > stop:
        return "Data „od” nie może być późniejsza niż data „do”."
    if setting == "holiday_stop" and value < start:
        return "Data „do” nie może być wcześniejsza niż data „od”."
    return None
