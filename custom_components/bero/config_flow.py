"""Konfiguracja integracji BERO: skan, propozycje i ręczne wpisanie adresu."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any
from urllib.parse import urlsplit

import aiohttp
import voluptuous as vol

from homeassistant.components.network import async_get_adapters, async_get_source_ip
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import http as ha_http
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BeroApi, BeroAuthError, BeroConnectionError, BeroError
from .const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_PREFIX,
    CONF_SCAN_INTERVAL,
    CONF_SENSOR_MAP,
    CONF_USERNAME,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_PREFIX,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    KNOWN_SENSOR_MAP,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    ROOM_VID_MAX,
    ROOM_VID_MIN,
    SCAN_CONCURRENCY,
    SCAN_TIMEOUT,
    SENSOR_VID_MAX,
    SENSOR_VID_MIN,
    room_vid_for_sensor,
    sensor_vid_for_room,
)
from .decode import clean_name, slugify

_LOGGER = logging.getLogger(__name__)

SKIP_OPTION = "pomin"


def _name_from_xml(text: str) -> str:
    """Wyciąga wartość rejestru device_name z odpowiedzi getregister.cgi."""
    marker = 'tid="device_name"'
    index = text.find(marker)
    if index < 0:
        return ""
    segment = text[index : index + 200]
    start = segment.find('v="')
    if start < 0:
        return ""
    raw = segment[start + 3 :].split('"', 1)[0]
    return clean_name(raw)


async def _candidate_prefixes(hass) -> list[str]:
    """Podsieci /24, w których może stać centralka: źródłowy IP, karty sieciowe, URL-e."""
    addresses: set[str] = set()

    def remember(value: str | None) -> None:
        if not value:
            return
        value = value.strip()
        if "://" in value:
            try:
                value = urlsplit(value).hostname or ""
            except ValueError:
                return
        if value and value.count(".") == 3:
            addresses.add(value)

    with contextlib.suppress(Exception):
        remember(await async_get_source_ip(hass))
    with contextlib.suppress(Exception):
        for adapter in await async_get_adapters(hass):
            for entry in adapter.get("ipv4", []):
                remember(entry.get("address"))
    # Adres przeglądarki użytkownika: w instalacjach w Dockerze to jedyna podsieć,
    # w której naprawdę stoi sprzęt (własny IP HA bywa wtedy mostkiem 172.x).
    request = ha_http.current_request.get()
    if request is not None:
        forwarded = request.headers.get("X-Forwarded-For", "")
        remember(forwarded.split(",")[0].strip() if forwarded else request.remote)
    remember(getattr(hass.config, "internal_url", None))
    remember(getattr(hass.config, "external_url", None))

    prefixes: list[str] = []
    for address in addresses:
        prefix = ".".join(address.split(".")[:3])
        if prefix in prefixes:
            continue
        if not prefix.startswith(("192.168.", "10.", "172.", "169.254.")):
            continue
        prefixes.append(prefix)
    # Podsieci prywatne typowe dla domowego LAN-u skanujemy najpierw.
    prefixes.sort(key=lambda item: 0 if item.startswith(("192.168.", "10.")) else 1)
    _LOGGER.debug("Skan BERO: podsieci %s", prefixes[:3])
    return prefixes[:3]


async def async_discover(
    hass,
    username: str | None = None,
    password: str | None = None,
    timeout: float = SCAN_TIMEOUT,
) -> list[dict[str, str]]:
    """Skan podsieci HA: szuka centralek BERO po /getregister.cgi?0@device_name.

    Centralka wymaga Basic auth (bez hasła zwraca 401 z realm „Enter your login…”),
    dlatego 401 z takim realm jest traktowany jako trafienie — nazwę urządzenia
    odczytamy dopiero po podaniu hasła (przycisk „Przeszukaj sieć ponownie”).
    """
    prefixes = await _candidate_prefixes(hass)
    if not prefixes:
        return []

    headers = (
        {"Authorization": aiohttp.encode_basic_auth(username, password)}
        if username and password
        else None
    )
    semaphore = asyncio.Semaphore(SCAN_CONCURRENCY)
    found: list[dict[str, str]] = []
    stats = {"timeout": 0, "error": 0}

    async def probe(session: aiohttp.ClientSession, address: str) -> None:
        async with semaphore:
            url = f"http://{address}/getregister.cgi?0@device_name"
            try:
                async with session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                    headers=headers,
                ) as resp:
                    if resp.status == 401:
                        realm = resp.headers.get("WWW-Authenticate", "")
                        if "Enter your login" in realm:
                            found.append({"host": address, "name": ""})
                        return
                    if resp.status != 200:
                        return
                    text = await resp.text(errors="replace")
            except TimeoutError:
                stats["timeout"] += 1
                return
            except (aiohttp.ClientError, OSError):
                stats["error"] += 1
                return
            if 'tid="device_name"' not in text:
                return
            found.append({"host": address, "name": _name_from_xml(text)})

    # Własna sesja: wspólna sesja HA ma własne limity połączeń i potrafi gubić
    # sondy przy 250+ równoległych zapytaniach (skan wychodził wtedy pusty).
    connector = aiohttp.TCPConnector(
        limit=SCAN_CONCURRENCY, limit_per_host=1, force_close=True
    )
    async with aiohttp.ClientSession(
        connector=connector, timeout=aiohttp.ClientTimeout(total=timeout)
    ) as session:
        await asyncio.gather(
            *(
                probe(session, f"{prefix}.{number}")
                for prefix in prefixes
                for number in range(1, 255)
            )
        )
    found.sort(key=lambda item: item["host"])
    if not found:
        _LOGGER.warning(
            "Skan BERO: brak centralek w podsieciach %s (timeout %s, błędy %s)",
            prefixes,
            stats["timeout"],
            stats["error"],
        )
    else:
        _LOGGER.debug("Skan BERO: trafienia %s", found)
    return found


class BeroConfigFlow(ConfigFlow, domain=DOMAIN):
    """Kreator dodawania centralki."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: list[dict[str, str]] = []
        self._scanned = False
        self._data: dict[str, Any] = {}
        self._rooms: dict[int, str] = {}
        self._sensors: dict[int, dict[str, str]] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None and user_input.get("skanuj"):
            self._discovered = await async_discover(
                self.hass,
                user_input.get(CONF_USERNAME),
                user_input.get(CONF_PASSWORD),
            )
            self._scanned = True
            if not self._discovered:
                errors["base"] = "nie_znaleziono"
            return self._form(errors)

        if user_input is not None:
            host = (user_input.get(CONF_HOST) or "").strip() or (
                user_input.get("propozycja") or ""
            ).strip()
            port = int(user_input.get(CONF_PORT) or DEFAULT_PORT)
            if not host:
                errors[CONF_HOST] = "required"
            else:
                try:
                    info = await self._async_probe(
                        host,
                        port,
                        user_input[CONF_USERNAME],
                        user_input[CONF_PASSWORD],
                    )
                except BeroAuthError:
                    errors["base"] = "invalid_auth"
                except BeroConnectionError:
                    errors["base"] = "cannot_connect"
                except BeroError:
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(info["mac"])
                    self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                    self._data = {
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_NAME: user_input.get(CONF_NAME) or info["name"] or DEFAULT_NAME,
                        CONF_PREFIX: (user_input.get(CONF_PREFIX) or DEFAULT_PREFIX).strip("_"),
                    }
                    self._rooms = info["rooms"]
                    self._sensors = info["sensors"]
                    return await self.async_step_sensors()
        else:
            if not self._scanned:
                self._discovered = await async_discover(self.hass)
                self._scanned = True

        return self._form(errors)

    def _form(self, errors: dict[str, str]) -> ConfigFlowResult:
        proposals = {
            item["host"]: (
                f"{item['name'] or 'BERO (wymaga logowania)'} — {item['host']}"
            )
            for item in self._discovered
        }
        default_host = next(iter(proposals), "")
        schema: dict[Any, Any] = {}
        if proposals:
            schema[vol.Optional("propozycja", default=default_host)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=host, label=label)
                            for host, label in proposals.items()
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            )
            schema[vol.Optional(CONF_HOST, default="")] = selector.TextSelector()
        else:
            schema[vol.Required(CONF_HOST)] = selector.TextSelector()
        schema[vol.Required(CONF_PORT, default=DEFAULT_PORT)] = int
        schema[vol.Required(CONF_USERNAME, default="admin")] = str
        schema[vol.Required(CONF_PASSWORD)] = selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        )
        schema[vol.Optional(CONF_NAME, default="")] = str
        schema[vol.Optional(CONF_PREFIX, default=DEFAULT_PREFIX)] = str
        schema[vol.Optional("skanuj", default=False)] = selector.BooleanSelector()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"znalezione": str(len(proposals))},
        )

    async def async_step_sensors(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            mapping = {
                key.split("_", 1)[1]: value
                for key, value in user_input.items()
                if key.startswith("sensor_") and value and value != SKIP_OPTION
            }
            options = {
                CONF_SENSOR_MAP: mapping,
                CONF_PREFIX: self._data.get(CONF_PREFIX, DEFAULT_PREFIX),
                CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            }
            return self.async_create_entry(
                title=self._data.get(CONF_NAME, DEFAULT_NAME),
                data=self._data,
                options=options,
            )

        guesses = self._guess_mapping()
        options_list = [
            selector.SelectOptionDict(value=SKIP_OPTION, label="— pomiń —"),
        ]
        options_list += [
            selector.SelectOptionDict(value=slugify(name), label=name)
            for name in sorted(self._rooms.values())
        ]
        schema: dict[Any, Any] = {}
        for vid in sorted(self._sensors):
            schema[vol.Required(f"sensor_{vid}", default=guesses.get(vid, SKIP_OPTION))] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options_list,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            )
        return self.async_show_form(
            step_id="sensors",
            data_schema=vol.Schema(schema),
            description_placeholders={
                "pokoje": str(len(self._rooms)),
                "czujniki": str(len(self._sensors)),
            },
        )

    def _guess_mapping(self) -> dict[int, str]:
        """Propozycja mapowania: reguła pozycyjna aplikacji myBERO (pokój 100+i → czujnik i+1)."""
        guesses: dict[int, str] = {}

        # Nadpisania z mapy sprawdzonej w aplikacji (np. czujnik zewnętrzny).
        room_slugs = {slugify(name) for name in self._rooms.values()}
        for sensor_vid_str, slug in KNOWN_SENSOR_MAP.items():
            sensor_vid = int(sensor_vid_str)
            if sensor_vid not in self._sensors:
                continue
            if slug not in room_slugs:
                continue
            guesses[sensor_vid] = slug

        # Reguła pozycyjna — obejmuje wszystkie pokoje, także te bez głowicy.
        for room_vid, room_name in self._rooms.items():
            sensor_vid = sensor_vid_for_room(room_vid)
            if sensor_vid in self._sensors and sensor_vid not in guesses:
                guesses[sensor_vid] = slugify(room_name)
        return guesses

    async def _async_probe(
        self, host: str, port: int, username: str, password: str
    ) -> dict[str, Any]:
        session = async_get_clientsession(self.hass)
        api = BeroApi(session, host, port, username, password)
        data = await api.async_get_sync()
        mac = clean_name(data.get(0, {}).get("eth_mac"))
        if not mac:
            raise BeroConnectionError("odpowiedź bez identyfikatora urządzenia")
        rooms = {
            vid: clean_name(regs.get("name"))
            for vid, regs in data.items()
            if ROOM_VID_MIN <= vid <= ROOM_VID_MAX
            and regs.get("name")
            and regs.get("enable") != "255"
        }
        sensors = {
            vid: regs
            for vid, regs in data.items()
            if SENSOR_VID_MIN <= vid <= SENSOR_VID_MAX and "temp" in regs
        }
        return {
            "mac": mac,
            "name": clean_name(data.get(0, {}).get("device_name")) or DEFAULT_NAME,
            "rooms": rooms,
            "sensors": sensors,
        }

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry: ConfigEntry | None = getattr(self, "_reauth_entry", None)
        errors: dict[str, str] = {}
        if user_input is not None and entry is not None:
            host = entry.data[CONF_HOST]
            port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
            try:
                await self._async_probe(
                    host, port, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
                )
            except BeroAuthError:
                errors["base"] = "invalid_auth"
            except BeroConnectionError:
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=entry.data.get(CONF_USERNAME, "admin") if entry else "admin",
                    ): str,
                    vol.Required(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        assert entry is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._async_probe(
                    user_input[CONF_HOST],
                    int(user_input[CONF_PORT]),
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                )
            except BeroAuthError:
                errors["base"] = "invalid_auth"
            except BeroConnectionError:
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_HOST: user_input[CONF_HOST],
                        CONF_PORT: int(user_input[CONF_PORT]),
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_NAME: user_input.get(CONF_NAME) or entry.data.get(CONF_NAME),
                    },
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                    vol.Required(
                        CONF_PORT, default=int(entry.data.get(CONF_PORT, DEFAULT_PORT))
                    ): int,
                    vol.Required(
                        CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "admin")
                    ): str,
                    vol.Required(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    ),
                    vol.Optional(
                        CONF_NAME, default=entry.data.get(CONF_NAME, DEFAULT_NAME)
                    ): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BeroOptionsFlow(config_entry)


class BeroOptionsFlow(OptionsFlow):
    """Opcje: interwał, przedrostek encji, mapowanie czujników."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            options = dict(self._entry.options)
            options[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            options[CONF_PREFIX] = (user_input.get(CONF_PREFIX) or DEFAULT_PREFIX).strip("_")
            mapping = dict(options.get(CONF_SENSOR_MAP) or {})
            for key, value in user_input.items():
                if not key.startswith("sensor_"):
                    continue
                vid = key.split("_", 1)[1]
                if value and value != SKIP_OPTION:
                    mapping[vid] = value
                else:
                    mapping.pop(vid, None)
            options[CONF_SENSOR_MAP] = mapping
            return self.async_create_entry(title="", data=options)

        coordinator = self.hass.data.get(DOMAIN, {}).get(self._entry.entry_id)
        current_map = self._entry.options.get(CONF_SENSOR_MAP) or {}
        rooms = list(getattr(coordinator, "rooms", {}) or {})
        options_list = [
            selector.SelectOptionDict(value=SKIP_OPTION, label="— pomiń —"),
        ]
        options_list += [
            selector.SelectOptionDict(
                value=slugify(coordinator.room_name(vid)) if coordinator else f"pokoj_{vid}",
                label=coordinator.room_name(vid) if coordinator else f"Pokój {vid}",
            )
            for vid in rooms
        ]
        schema: dict[Any, Any] = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=int(self._entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
            ): vol.All(int, vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)),
            vol.Optional(
                CONF_PREFIX,
                default=self._entry.options.get(CONF_PREFIX, DEFAULT_PREFIX),
            ): str,
        }
        if coordinator is not None:
            for vid in sorted(coordinator.sensors):
                # Domyślnie pokazujemy przypisanie z reguły myBERO (pokój 100+i → czujnik i+1),
                # a nie puste „pomiń” — użytkownik tylko koryguje wyjątki.
                default = current_map.get(str(vid))
                if not default:
                    room_vid = room_vid_for_sensor(vid)
                    default = (
                        slugify(coordinator.room_name(room_vid))
                        if room_vid in coordinator.rooms
                        else SKIP_OPTION
                    )
                schema[
                    vol.Required(f"sensor_{vid}", default=default)
                ] = selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options_list,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
