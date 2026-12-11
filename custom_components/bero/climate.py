"""Termostaty pokojów (climate) integracji BERO."""
from __future__ import annotations

import logging
from typing import Any, ClassVar

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BLOCK_BY_VALUE, DOMAIN, PRESETS, THRESHOLD_REGS
from .coordinator import BeroCoordinator
from .decode import to_float, to_int
from .entity import BeroRoomEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    # Termostat tylko tam, gdzie jest głowica TH2 — pokój z samym czujnikiem
    # (np. „Na podwórku" z BT2) nie ma czym sterować.
    async_add_entities(
        [
            BeroRoomThermostat(coordinator, vid)
            for vid in sorted(coordinator.rooms)
            if coordinator.room_has_head(vid)
        ]
    )


class BeroRoomThermostat(BeroRoomEntity, ClimateEntity):
    """Termostat pokoju: presety Obniżona / Komfortowa / Komfort plus."""

    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes: ClassVar[list[HVACMode]] = [HVACMode.OFF, HVACMode.HEAT]
    _attr_preset_modes: ClassVar[list[str]] = list(PRESETS)
    # Krok nastawy w stopniach. W HA to `_attr_target_temperature_step` — nie ma
    # wariantu „native_*" (ten atrybut po prostu nie istnieje i jest ignorowany,
    # przez co karta termostatu schodziła do domyślnych 0,5 °C).
    _attr_target_temperature_step = 0.1
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
    )

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(coordinator, vid, key="thermostat", name=None)

    # ------------------------------------------------------------------ stan
    @property
    def _temp_pre(self) -> int:
        return to_int(self.room_value("temp_pre"), 0)

    @property
    def _base(self) -> int:
        return self._temp_pre % 4

    @property
    def _offset(self) -> int:
        return self._temp_pre - self._base

    @property
    def native_current_temperature(self) -> float | None:
        # Aplikacja myBERO pokazuje temperaturę pokoju z czujnika BT5B (nie z głowicy),
        # np. Kuchnia 18,5 °C przy głowicy o vtemp 24,1 — więc czujnik ma pierwszeństwo.
        value = to_float(self.sensor_value("temp"))
        if value is None:
            value = to_float(self.head_value("vtemp"))
        return value

    @property
    def current_humidity(self) -> float | None:
        return to_float(self.sensor_value("rh"))

    @property
    def native_target_temperature(self) -> float | None:
        return to_float(self.room_value("temp"))

    @property
    def min_temp(self) -> float:
        # W HA min/max to właściwości cache'owane (_attr_min_temp), nie „native_*";
        # zakres z Opcji wpisu (domyślnie 10–40 °C).
        return self.coordinator.min_temp

    @property
    def max_temp(self) -> float:
        return self.coordinator.max_temp

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.OFF if self._base == 0 else HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        if self._base == 0:
            return HVACAction.OFF
        if self.room_value("heat") == "1":
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def preset_mode(self) -> str:
        return PRESETS[self._base]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        sensor_vid = self.coordinator.room_sensor_vid(self.vid)
        attributes: dict[str, Any] = {
            "vid": self.vid,
            "czujnik_vid": sensor_vid,
            "zrodlo_temperatury": "czujnik" if sensor_vid is not None else "głowica",
            "temp_pre": self._temp_pre,
            "blokada": BLOCK_BY_VALUE.get(
                self._offset, f"niestandardowa ({self._offset})"
            ),
            "prog_obnizona": to_float(self.room_value("t_lo")),
            "prog_komfortowa": to_float(self.room_value("t_norm")),
            "prog_komfort_plus": to_float(self.room_value("t_hi")),
            "grzanie": self.room_value("heat") == "1",
            "okno": to_int(self.room_value("alarm"), 0) & 1 == 1,
        }
        head_vid = self.coordinator.room_head_vid(self.vid)
        head = self.head
        if head_vid is not None and head is not None:
            minimum = to_int(head.get("vpos_min"), 0)
            span = to_int(head.get("vpos_range"), 0)
            position = to_int(head.get("vpos"), 0)
            opening = round((position - minimum) / span * 100) if span else None
            attributes.update(
                {
                    "glowica_vid": head_vid,
                    "otwarcie_zaworu": opening,
                    "bateria_glowicy": to_int(head.get("bat")),
                    "sygnal_glowicy": to_int(head.get("sig")),
                }
            )
        return attributes

    # ------------------------------------------------------------------ zapis
    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        base = self._base
        register = THRESHOLD_REGS[max(base - 1, 0)]
        values: list[tuple[int, str, Any]] = [
            (self.vid, register, f"{float(temperature):.1f}")
        ]
        if base == 0:
            values.append((self.vid, "temp_pre", 1 + self._offset))
        await self.coordinator.async_write(values)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.coordinator.async_write_temp_pre(self.vid, self._offset)
            return
        base = self._base or 1
        await self.coordinator.async_write_temp_pre(self.vid, base + self._offset)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode not in PRESETS:
            return
        await self.coordinator.async_write_temp_pre(
            self.vid, PRESETS.index(preset_mode) + self._offset
        )
