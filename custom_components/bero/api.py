"""Klient HTTP API centralki BERO."""
from __future__ import annotations

import base64
import re
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import MAX_REGS_PER_REQUEST


class BeroError(Exception):
    """Błąd komunikacji z centralką."""


class BeroAuthError(BeroError):
    """Błędne dane logowania (HTTP 401)."""


class BeroConnectionError(BeroError):
    """Brak połączenia z centralką."""


class BeroPermissionError(BeroError):
    """Centralka odrzuciła zapis — konto nie ma uprawnień (wymagany root)."""


_TAG_RE = re.compile(r"<reg\s+([^/>]+)/>")
_ATTR_RE = re.compile(r'([a-zA-Z_]+)="([^"]*)"')


def parse_sync(text: str) -> dict[int, dict[str, str]]:
    """Zamienia syncvalues.cgi na słownik {vid: {rejestr: wartość}}."""
    data: dict[int, dict[str, str]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(";")
        if not parts[0].isdigit():
            continue
        vid = int(parts[0])
        regs = data.setdefault(vid, {})
        for item in parts[2:]:
            if ":" in item:
                key, value = item.split(":", 1)
                regs[key] = value
    return data


def parse_registers(text: str) -> dict[tuple[int, str], dict[str, str]]:
    """Zamienia odpowiedź getregister/setregister na {(vid, rejestr): atrybuty}."""
    out: dict[tuple[int, str], dict[str, str]] = {}
    for tag in _TAG_RE.finditer(text):
        attrs = dict(_ATTR_RE.findall(tag.group(1)))
        try:
            vid = int(attrs.get("vid", "-1"))
        except ValueError:
            continue
        tid = attrs.get("tid")
        if not tid:
            continue
        out[(vid, tid)] = {
            k: v for k, v in attrs.items() if k not in ("vid", "tid")
        }
    return out


class BeroApi:
    """Cienki klient HTTP centralki (Basic auth)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self.host = host
        self.port = port
        # Basic auth przez nagłówek: aiohttp 3.14 deprecjonuje `auth=`, a aiohttp 4 je usuwa.
        # Base64 liczymy sami, żeby nie zależeć od wersji aiohttp.
        token = base64.b64encode(f"{username}:{password or ''}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}"}

    @property
    def base_url(self) -> str:
        if self.port in (0, 80):
            return f"http://{self.host}"
        return f"http://{self.host}:{self.port}"

    async def _request(self, path: str) -> str:
        try:
            async with self._session.get(
                self.base_url + path,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status == 401:
                    raise BeroAuthError("HTTP 401")
                if resp.status != 200:
                    raise BeroError(f"HTTP {resp.status}")
                return await resp.text(errors="replace")
        except TimeoutError as err:
            raise BeroConnectionError("przekroczono czas oczekiwania") from err
        except aiohttp.ClientError as err:
            raise BeroConnectionError(str(err)) from err

    # ------------------------------------------------------------------ odczyt
    async def async_get_sync(self) -> dict[int, dict[str, str]]:
        return parse_sync(await self._request("/syncvalues.cgi"))

    async def async_get_registers(
        self, pairs: list[tuple[int, str]]
    ) -> dict[tuple[int, str], dict[str, str]]:
        """Odczyt rejestrów; centralka przyjmuje maks. 20 na jedno żądanie.

        Powyżej limitu nadmiarowe pary są po cichu pomijane w odpowiedzi, więc
        dzielimy zapytanie na porcje i scalamy wynik.
        """
        if len(pairs) <= MAX_REGS_PER_REQUEST:
            return await self._async_get_registers_chunk(pairs)
        merged: dict[tuple[int, str], dict[str, str]] = {}
        for start in range(0, len(pairs), MAX_REGS_PER_REQUEST):
            chunk = pairs[start : start + MAX_REGS_PER_REQUEST]
            merged.update(await self._async_get_registers_chunk(chunk))
        return merged

    async def _async_get_registers_chunk(
        self, pairs: list[tuple[int, str]]
    ) -> dict[tuple[int, str], dict[str, str]]:
        query = "&".join(f"{vid}@{tid}" for vid, tid in pairs)
        return parse_registers(await self._request(f"/getregister.cgi?{query}"))

    async def async_set_registers(
        self, values: list[tuple[int, str, Any]]
    ) -> dict[tuple[int, str], dict[str, str]]:
        if len(values) <= MAX_REGS_PER_REQUEST:
            return await self._async_set_registers_chunk(values)
        merged: dict[tuple[int, str], dict[str, str]] = {}
        for start in range(0, len(values), MAX_REGS_PER_REQUEST):
            chunk = values[start : start + MAX_REGS_PER_REQUEST]
            merged.update(await self._async_set_registers_chunk(chunk))
        return merged

    async def _async_set_registers_chunk(
        self, values: list[tuple[int, str, Any]]
    ) -> dict[tuple[int, str], dict[str, str]]:
        query = "&".join(
            f"{vid}@{tid}={quote(str(value), safe='')}" for vid, tid, value in values
        )
        regs = parse_registers(await self._request(f"/setregister.cgi?{query}"))
        # Centralka przyjmuje żądanie (cmd status="ok") i odmawia per rejestr.
        denied = sorted(
            f"{vid}@{tid}"
            for (vid, tid), attrs in regs.items()
            if attrs.get("status") == "access_denied"
        )
        if denied:
            raise BeroPermissionError(
                "centralka odrzuciła zapis (wymagane konto root): " + ", ".join(denied)
            )
        missing = sorted(
            f"{vid}@{tid}"
            for (vid, tid), attrs in regs.items()
            if attrs.get("status") == "not_found"
        )
        if missing:
            raise BeroError("rejestr nie istnieje: " + ", ".join(missing))
        return regs

    async def close(self) -> None:
        """Zamyka sesję HTTP."""
        await self._session.close()

    async def async_get_accesslevel(self) -> int:
        regs = await self.async_get_registers([(0, "accesslevel")])
        raw = regs.get((0, "accesslevel"), {}).get("v")
        try:
            return int(float(raw or ""))
        except ValueError:
            return -1
