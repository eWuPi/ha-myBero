"""Koordynator danych centralki BERO."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import BeroApi, BeroAuthError, BeroConnectionError, BeroError
from .const import (
    CENTRAL_VID,
    CONF_NAME,
    CONF_PREFIX,
    CONF_SCAN_INTERVAL,
    CONF_SENSOR_MAP,
    DEFAULT_NAME,
    DEFAULT_PREFIX,
    DEFAULT_SCAN_INTERVAL,
    DOCUMENTATION_URL,
    DOMAIN,
    HEAD_VID_MAX,
    HEAD_VID_MIN,
    KNOWN_SENSOR_MAP,
    ROOM_VID_MAX,
    ROOM_VID_MIN,
    SENSOR_VID_MAX,
    SENSOR_VID_MIN,
    sensor_vid_for_room,
)
from .decode import (
    build_tbl,
    clean_name,
    decode_tbl,
    describe_tbl,
    slugify,
    to_float,
    to_int,
)

_LOGGER = logging.getLogger(__name__)

# Nazwy re-eksportowane dla zgodności: moduły i narzędzia sięgają po nie
# historycznie przez `coordinator.*`.
__all__ = [
    "BeroCoordinator",
    "build_tbl",
    "clean_name",
    "decode_tbl",
    "describe_tbl",
    "slugify",
    "to_float",
    "to_int",
]


class BeroCoordinator(DataUpdateCoordinator[dict[int, dict[str, str]]]):
    """Jedno syncvalues.cgi na cykl dla całej centralki."""

    # Uprawnienia konta z wpisu: 0–1 = admin, 2 = root. Rejestry z priv="wrrr"
    # (p1, wnd_cfg, downforce) przyjmuje tylko root — admin dostaje access_denied.
    access_level: int = -1

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: BeroApi) -> None:
        self.api = api
        self.entry = entry
        prefix = entry.options.get(CONF_PREFIX) or entry.data.get(CONF_PREFIX) or DEFAULT_PREFIX
        self.prefix = prefix.strip("_").lower() or DEFAULT_PREFIX
        interval = entry.options.get(CONF_SCAN_INTERVAL) or DEFAULT_SCAN_INTERVAL
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=interval),
            config_entry=entry,
        )
        self.mac: str = ""
        self.central_device_id: str | None = None
        self.firmware: str = ""
        self.hardware: str = ""
        self.central_name: str = entry.data.get(CONF_NAME) or DEFAULT_NAME
        self.min_temp: float = 10.0
        self.max_temp: float = 40.0
        self.access_level = -1
        self.sensor_map: dict[int, str] = {
            int(k): v for k, v in (entry.options.get(CONF_SENSOR_MAP) or {}).items()
        }
        if not self.sensor_map:
            # Brak mapy w opcjach (wpis sprzed jej wprowadzenia) — użyj mapy odczytanej
            # z aplikacji myBERO, żeby pokoje od razu miały swoje czujniki.
            self.sensor_map = {int(k): v for k, v in KNOWN_SENSOR_MAP.items()}

    # ------------------------------------------------------------------ model
    @property
    def central(self) -> dict[str, str]:
        return self.data.get(CENTRAL_VID, {}) if self.data else {}

    @property
    def rooms(self) -> dict[int, dict[str, str]]:
        out: dict[int, dict[str, str]] = {}
        for vid, regs in (self.data or {}).items():
            if not ROOM_VID_MIN <= vid <= ROOM_VID_MAX:
                continue
            if regs.get("enable", "255") in ("255", "") or not clean_name(regs.get("name")):
                continue
            out[vid] = regs
        return out

    @property
    def heads(self) -> dict[int, dict[str, str]]:
        out: dict[int, dict[str, str]] = {}
        for vid, regs in (self.data or {}).items():
            if HEAD_VID_MIN <= vid <= HEAD_VID_MAX and "room_id" in regs:
                out[vid] = regs
        return out

    @property
    def sensors(self) -> dict[int, dict[str, str]]:
        out: dict[int, dict[str, str]] = {}
        for vid, regs in (self.data or {}).items():
            if SENSOR_VID_MIN <= vid <= SENSOR_VID_MAX and "temp" in regs:
                out[vid] = regs
        return out

    def room_name(self, vid: int) -> str:
        return clean_name(self.rooms.get(vid, {}).get("name")) or f"Pokój {vid}"

    def room_slug(self, vid: int) -> str:
        return slugify(self.room_name(vid))

    def room_head(self, vid: int) -> dict[str, str] | None:
        for regs in self.heads.values():
            if to_int(regs.get("room_id"), -1) == vid - ROOM_VID_MIN:
                return regs
        return None

    def room_head_vid(self, vid: int) -> int | None:
        for head_vid, regs in self.heads.items():
            if to_int(regs.get("room_id"), -1) == vid - ROOM_VID_MIN:
                return head_vid
        return None

    def room_has_head(self, vid: int) -> bool:
        """Czy pokój ma głowicę TH2 (termostat).

        Pokój bez głowicy (np. „Na podwórku" z czujnikiem BT2) nie ma czym
        sterować: nie tworzymy dla niego climate, progów, presetów, blokad
        ani przełącznika okna — zostają tylko encje czujnika.
        """
        return self.room_head(vid) is not None


    def room_sensor(self, vid: int) -> dict[str, str] | None:
        sensor_vid = self.room_sensor_vid(vid)
        return self.sensors.get(sensor_vid) if sensor_vid is not None else None

    def room_sensor_vid(self, vid: int) -> int | None:
        """Czujnik pokoju: najpierw nadpisanie z Opcji, potem reguła pozycyjna."""
        slug = self.room_slug(vid)
        for sensor_vid, slug_value in self.sensor_map.items():
            if slug_value == slug and sensor_vid in self.sensors:
                return sensor_vid
        # Reguła aplikacji myBERO: pokój 100+i → czujnik i+1 (o ile czujnik istnieje).
        candidate = sensor_vid_for_room(vid)
        if candidate in self.sensors:
            return candidate
        return None

    # --------------------------------------------------------------- nazewnictwo
    def object_id(self, *parts: str) -> str:
        return "_".join([self.prefix, *[slugify(part) for part in parts if part]])

    def unique_id(self, *parts: str) -> str:
        root = slugify(self.mac) if self.mac else self.entry.entry_id
        return "_".join([root, *[slugify(p) for p in parts if p]])

    @property
    def central_device_info(self) -> DeviceInfo:
        info = DeviceInfo(
            identifiers={(DOMAIN, f"{self.mac or self.entry.entry_id}_central")},
            manufacturer="BERO",
            model="Centralka BERO",
            name=f"{self.central_name} (centrala)",
            sw_version=self.firmware or None,
            hw_version=self.hardware or None,
            configuration_url=DOCUMENTATION_URL,
        )
        return info

    def room_device_info(self, vid: int) -> DeviceInfo:
        name = self.room_name(vid)
        head = self.room_head(vid)
        sensor = self.room_sensor(vid)
        model_parts = []
        if head is not None:
            model_parts.append("głowica")
        if sensor is not None:
            model_parts.append("czujnik")
        model = f"Pokój ID {vid}"
        if model_parts:
            model += " (" + " + ".join(model_parts) + ")"
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.mac or self.entry.entry_id}_room_{vid}")},
            manufacturer="BERO",
            model=model,
            name=name,
            via_device_id=getattr(self, "central_device_id", None),
        )

    # ------------------------------------------------------------------ cykl
    async def async_load_meta(self) -> None:
        """MAC, wersje i zakresy progów (raz, przy starcie)."""
        try:
            regs = await self.api.async_get_registers(
                [
                    (CENTRAL_VID, "device_name"),
                    (CENTRAL_VID, "device_soft_version"),
                    (CENTRAL_VID, "device_hard_version"),
                    (CENTRAL_VID, "eth_mac"),
                ]
            )
        except BeroError as err:
            raise UpdateFailed(f"Nie mogę odczytać danych centralki: {err}") from err
        self.mac = clean_name(regs.get((CENTRAL_VID, "eth_mac"), {}).get("v")) or ""
        self.firmware = regs.get((CENTRAL_VID, "device_soft_version"), {}).get("v") or ""
        self.hardware = regs.get((CENTRAL_VID, "device_hard_version"), {}).get("v") or ""
        device_name = clean_name(regs.get((CENTRAL_VID, "device_name"), {}).get("v"))
        if device_name:
            self.central_name = device_name

        try:
            ranges = await self.api.async_get_registers(
                [(ROOM_VID_MIN, "t_lo"), (ROOM_VID_MIN, "t_norm"), (ROOM_VID_MIN, "t_hi")]
            )
        except BeroError:
            return
        for (_, _tid), attrs in ranges.items():
            low = to_float(attrs.get("min"), 0.0) or 0.0
            high = to_float(attrs.get("max"), 0.0) or 0.0
            if high > low > 0:
                self.min_temp = low
                self.max_temp = high
                break

    async def _async_update_data(self) -> dict[int, dict[str, str]]:
        try:
            data = await self.api.async_get_sync()
        except BeroAuthError as err:
            raise UpdateFailed("Błędne dane logowania do centralki BERO") from err
        except BeroConnectionError as err:
            raise UpdateFailed(f"Brak łączności z centralką BERO: {err}") from err
        except BeroError as err:
            raise UpdateFailed(f"Błąd centralki BERO: {err}") from err
        self.mac = self.mac or clean_name(data.get(CENTRAL_VID, {}).get("eth_mac"))
        return data

    # ---------------------------------------------------------------- zapisy
    async def async_write(self, values: list[tuple[int, str, Any]]) -> None:
        """Zapis rejestrów + natychmiastowe odświeżenie stanu."""
        await self.api.async_set_registers(values)
        await self.async_request_refresh()

    async def async_write_temp_pre(self, vid: int, value: int) -> None:
        await self.async_write([(vid, "temp_pre", int(value))])
