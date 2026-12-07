"""Testy klienta HTTP i parserów odpowiedzi centralki."""
from __future__ import annotations

import asyncio
from typing import Any

import pytest
from bero.api import (
    BeroApi,
    BeroAuthError,
    BeroConnectionError,
    BeroError,
    BeroPermissionError,
    parse_registers,
    parse_sync,
)

# --- parsery ---------------------------------------------------------------


def test_parse_sync_counts_devices(sync_text: str) -> None:
    data = parse_sync(sync_text)
    assert 0 in data, "centralka (vid 0)"
    assert 101 in data, "pokój"
    assert data[0]["device_type"] == "bero"
    assert data[101]["t_norm"] == "21.50"


def test_parse_sync_skips_comment_and_bad_lines(sync_text: str) -> None:
    text = "komentarz\n\nnie-numer;1;2\n" + sync_text
    data = parse_sync(text)
    assert all(isinstance(vid, int) for vid in data)


def test_parse_sync_keeps_values_with_colon() -> None:
    data = parse_sync("0;1;s:1;tz:CET-1CEST%2CM3.5.0%2F2\n")
    assert data[0]["tz"] == "CET-1CEST%2CM3.5.0%2F2"


def test_parse_registers() -> None:
    text = (
        '<reg vid="0" tid="accesslevel" v="3" />'
        '<reg vid="101" tid="t_norm" v="21.50" min="10" max="40" />'
    )
    regs = parse_registers(text)
    assert regs[(0, "accesslevel")] == {"v": "3"}
    assert regs[(101, "t_norm")]["max"] == "40"


def test_parse_registers_skips_entries_without_tid_or_vid() -> None:
    text = '<reg vid="x" tid="temp" v="3" /><reg vid="5" v="1" />'
    assert parse_registers(text) == {}


# --- klient -----------------------------------------------------------------


class FakeResponse:
    def __init__(self, status: int = 200, body: str = "") -> None:
        self.status = status
        self._body = body

    async def text(self, errors: str = "strict") -> str:
        return self._body

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None


class FakeSession:
    def __init__(self, responses: list[FakeResponse] | None = None, exc: Exception | None = None):
        self.responses = responses or []
        self.exc = exc
        self.urls: list[str] = []
        self.headers: list[dict[str, str]] = []

    def get(self, url: str, headers: dict[str, str] | None = None, timeout: Any = None):
        self.urls.append(url)
        self.headers.append(headers or {})
        if self.exc is not None:
            raise self.exc
        return self.responses.pop(0)

    async def close(self) -> None:
        return None


def make_api(session: FakeSession, port: int = 80) -> BeroApi:
    return BeroApi(session, "192.168.1.50", port, "login", "haslo")


def run(coro):
    return asyncio.run(coro)


def test_base_url_omits_default_port() -> None:
    assert make_api(FakeSession(), 80).base_url == "http://192.168.1.50"
    assert make_api(FakeSession(), 0).base_url == "http://192.168.1.50"
    assert make_api(FakeSession(), 8080).base_url == "http://192.168.1.50:8080"


def test_basic_auth_header_is_sent() -> None:
    session = FakeSession([FakeResponse(200, "0;1;s:1;temp:1\n")])
    run(make_api(session).async_get_sync())
    assert session.headers[0]["Authorization"].startswith("Basic ")


def test_http_401_raises_auth_error() -> None:
    session = FakeSession([FakeResponse(401)])
    with pytest.raises(BeroAuthError):
        run(make_api(session).async_get_sync())


def test_http_500_raises_generic_error() -> None:
    session = FakeSession([FakeResponse(500)])
    with pytest.raises(BeroError):
        run(make_api(session).async_get_sync())


def test_timeout_is_connection_error() -> None:
    session = FakeSession(exc=TimeoutError())
    with pytest.raises(BeroConnectionError):
        run(make_api(session).async_get_sync())


def test_get_registers_splits_above_20_pairs() -> None:
    body = '<reg vid="100" tid="t_norm" v="21.00" />'
    session = FakeSession([FakeResponse(200, body), FakeResponse(200, body)])
    pairs = [(vid, "t_norm") for vid in range(100, 125)]  # 25 par
    run(make_api(session).async_get_registers(pairs))
    assert len(session.urls) == 2
    assert session.urls[0].count("@") == 20
    assert session.urls[1].count("@") == 5


def test_set_registers_raises_on_access_denied() -> None:
    body = '<reg vid="0" tid="wnd_cfg" status="access_denied" />'
    session = FakeSession([FakeResponse(200, body)])
    with pytest.raises(BeroPermissionError):
        run(make_api(session).async_set_registers([(0, "wnd_cfg", 63)]))


def test_set_registers_raises_on_missing_register() -> None:
    body = '<reg vid="101" tid="t_norm" status="not_found" />'
    session = FakeSession([FakeResponse(200, body)])
    with pytest.raises(BeroError):
        run(make_api(session).async_set_registers([(101, "t_norm", 21)]))


def test_set_registers_success() -> None:
    body = '<reg vid="101" tid="t_norm" status="ok" />'
    session = FakeSession([FakeResponse(200, body)])
    regs = run(make_api(session).async_set_registers([(101, "t_norm", 21)]))
    assert regs[(101, "t_norm")]["status"] == "ok"


def test_accesslevel_parsing() -> None:
    session = FakeSession([FakeResponse(200, '<reg vid="0" tid="accesslevel" v="3" />')])
    assert run(make_api(session).async_get_accesslevel()) == 3


def test_accesslevel_invalid_value() -> None:
    session = FakeSession([FakeResponse(200, '<reg vid="0" tid="accesslevel" v="" />')])
    assert run(make_api(session).async_get_accesslevel()) == -1
