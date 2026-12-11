"""Encje number (progi temperatur i parametry centralki) BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import BeroCoordinator
from .decode import to_float
from .entity import BeroCentralEntity, BeroRoomEntity

_LOGGER = logging.getLogger(__name__)

ROOM_THRESHOLDS = (
    ("t_lo", "prog_obnizona", "Próg obniżona"),
    ("t_norm", "prog_komfortowa", "Próg komfortowa"),
    ("t_hi", "prog_komfort_plus", "Próg komfort plus"),
)


def _render(value: float, step: float) -> str:
    """Formatuje wartość do zapisu w centralce z dokładnością wynikającą z kroku."""
    if step >= 1:
        return str(round(value))
    decimals = 1 if step >= 0.1 else 2
    return f"{round(value, decimals):.{decimals}f}"


@dataclass(frozen=True, kw_only=True)
class CentralNumber:
    register: str
    key: str
    name: str
    minimum: float
    maximum: float
    step: float
    unit: str | None = None
    device_class: NumberDeviceClass | None = None


CENTRAL_NUMBERS: tuple[CentralNumber, ...] = (
    CentralNumber(
        register="holiday_temp",
        key="temperatura_urlopowa",
        name="Temperatura urlopowa",
        minimum=2,
        maximum=40,
        step=0.1,
        unit=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
    ),
    CentralNumber(
        register="temp_no_frost",
        key="temperatura_antyzamrozeniowa",
        name="Antyzamrożenie",
        minimum=2,
        maximum=15,
        step=0.1,
        unit=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
    ),
    CentralNumber(
        register="temp_hist",
        key="histereza_temperatury",
        name="Histereza temperatury",
        minimum=0.3,
        maximum=10,
        step=0.1,
        unit=UnitOfTemperature.CELSIUS,
    ),
    CentralNumber(
        register="rh_hist",
        key="histereza_wilgotnosci",
        name="Histereza wilgotności",
        minimum=1,
        maximum=10,
        step=1,
        unit="%",
    ),
    CentralNumber(
        register="wnd_hist",
        key="prog_okna",
        name="Spadek temperatury = otwarte okno",
        minimum=0.3,
        maximum=5,
        step=0.05,
        unit=UnitOfTemperature.CELSIUS,
    ),
    CentralNumber(
        register="wnd_time",
        key="czas_okna",
        name="Czas zamknięcia głowic",
        minimum=4,
        maximum=60,
        step=1,
        unit="min",
    ),
    CentralNumber(
        register="trv_min_pos",
        key="minimalne_otwarcie_zaworu",
        name="Minimalne otwarcie zaworu",
        minimum=0,
        maximum=50,
        step=1,
        unit="%",
    ),
    CentralNumber(
        register="trv_calib_hour",
        key="godzina_kalibracji",
        name="Godzina kalibracji głowic",
        minimum=0,
        maximum=23,
        step=1,
    ),
    CentralNumber(
        register="rf_channel",
        key="kanal_radiowy",
        name="Kanał radiowy",
        minimum=0,
        maximum=4,
        step=1,
    ),
    CentralNumber(
        register="rf_band",
        key="pasmo_radiowe",
        name="Pasmo radiowe",
        minimum=0,
        maximum=6,
        step=1,
    ),
    CentralNumber(
        register="rf_power",
        key="moc_nadawania",
        name="Moc nadawania",
        minimum=0,
        maximum=10,
        step=1,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[NumberEntity] = []
    # Progi presetów ustawia się na głowicy — bez głowicy nie ma czego zmieniać.
    for vid in sorted(coordinator.rooms):
        if not coordinator.room_has_head(vid):
            continue
        for register, key, name in ROOM_THRESHOLDS:
            entities.append(BeroRoomThreshold(coordinator, vid, register, key, name))
    for description in CENTRAL_NUMBERS:
        entities.append(BeroCentralNumber(coordinator, description))
    async_add_entities(entities)


class BeroRoomThreshold(BeroRoomEntity, NumberEntity):
    """Próg temperatury presetu (10–40 °C z centralki)."""

    _attr_mode = NumberMode.BOX
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = NumberDeviceClass.TEMPERATURE

    def __init__(
        self,
        coordinator: BeroCoordinator,
        vid: int,
        register: str,
        key: str,
        name: str,
    ) -> None:
        super().__init__(
            coordinator, vid, key=f"number_{register}", name=name, suffix=key
        )
        self._register = register

    @property
    def native_value(self) -> float | None:
        return to_float(self.room_value(self._register))

    @property
    def native_min_value(self) -> float:
        return self.coordinator.min_temp

    @property
    def native_max_value(self) -> float:
        return self.coordinator.max_temp

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_write(
            [(self.vid, self._register, f"{value:.2f}")]
        )


class BeroCentralNumber(BeroCentralEntity, NumberEntity):
    """Parametr centralki."""

    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: BeroCoordinator, description: CentralNumber) -> None:
        super().__init__(
            coordinator, key=f"number_{description.register}", name=description.name, suffix=description.key
        )
        self._description = description
        self._attr_native_min_value = description.minimum
        self._attr_native_max_value = description.maximum
        self._attr_native_step = description.step
        self._attr_native_unit_of_measurement = description.unit
        if description.device_class is not None:
            self._attr_device_class = description.device_class

    @property
    def native_value(self) -> float | None:
        return to_float(self.central_value(self._description.register))

    async def async_set_native_value(self, value: float) -> None:
        rendered = _render(value, self._description.step)
        await self.coordinator.async_write(
            [(0, self._description.register, rendered)]
        )
