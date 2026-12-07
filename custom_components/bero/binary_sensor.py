"""Encje binary_sensor integracji BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, ROOM_ALARM_WINDOW, ROOM_VID_MIN
from .coordinator import BeroCoordinator
from .decode import alarm_active, alarm_flags, to_int
from .entity import BeroCentralEntity, BeroRoomEntity

_LOGGER = logging.getLogger(__name__)

# Alarmy samej centralki (rejestry centralki, nie urządzeń w pokojach).
CENTRAL_ALARM_REGS = {
    "alarm_sdcard": "karta SD",
    "alarm_gsm": "moduł GSM",
    "alarm_ipconflict": "konflikt adresów IP",
}


@dataclass(frozen=True, kw_only=True)
class CentralBinary:
    register: str
    key: str
    name: str
    icon: str
    device_class: BinarySensorDeviceClass | None = None


CENTRAL_BINARY: tuple[CentralBinary, ...] = (
    CentralBinary(
        register="holiday_state",
        key="urlop_aktywny",
        name="Urlop aktywny",
        icon="mdi:airplane",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    CentralBinary(
        register="alarm_ipconflict",
        key="konflikt_adresow_ip",
        name="Konflikt adresów IP",
        icon="mdi:ip-alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    CentralBinary(
        register="alarm_sdcard",
        key="awaria_karty_sd",
        name="Awaria karty SD",
        icon="mdi:sd-alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    CentralBinary(
        register="alarm_gsm",
        key="alarm_gsm",
        name="Alarm GSM",
        icon="mdi:sim-alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = []
    for vid in sorted(coordinator.rooms):
        has_head = coordinator.room_has_head(vid)
        sensor = coordinator.room_sensor(vid)
        if not has_head and sensor is None:
            continue
        if has_head:
            entities.append(BeroRoomWindow(coordinator, vid))
            entities.append(BeroRoomHeating(coordinator, vid))
            # Głowica ma własny rejestr `alarm` — osobna encja alarmu.
            entities.append(BeroHeadAlarm(coordinator, vid))
        # Czujnik ma własny rejestr `alarm` — także w pokoju bez głowicy (BT2).
        if sensor is not None:
            entities.append(BeroSensorAlarm(coordinator, vid))
        # Suma alarmów pokoju — zachowane dla zgodności z istniejącymi automatyzacjami.
        entities.append(BeroRoomProblem(coordinator, vid))
    for description in CENTRAL_BINARY:
        entities.append(BeroCentralBinarySensor(coordinator, description))
    entities.append(BeroCentralAlarm(coordinator))
    async_add_entities(entities)


class BeroRoomWindow(BeroRoomEntity, BinarySensorEntity):
    """Wykryte otwarte okno (bit 0 alarmu pokoju)."""

    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="okno", name="Okno", suffix="okno"
        )

    @property
    def is_on(self) -> bool:
        return bool(to_int(self.room_value("alarm"), 0) & ROOM_ALARM_WINDOW)


class BeroRoomHeating(BeroRoomEntity, BinarySensorEntity):
    """Czy pokój jest aktualnie grzany."""

    _attr_device_class = BinarySensorDeviceClass.HEAT
    _attr_icon = "mdi:radiator"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="grzanie", name="Grzanie", suffix="grzanie"
        )

    @property
    def is_on(self) -> bool:
        return self.room_value("heat") == "1"


class BeroRoomDeviceAlarm(BeroRoomEntity, BinarySensorEntity):
    """Wspólna baza alarmu pojedynczego urządzenia w pokoju."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def _raw(self) -> str | None:
        raise NotImplementedError

    @property
    def is_on(self) -> bool:
        return alarm_active(self._raw())

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        raw = to_int(self._raw(), 0)
        return {"rejestr_alarmu": raw, **alarm_flags(raw)}


class BeroHeadAlarm(BeroRoomDeviceAlarm):
    """Alarm głowicy termostatycznej (TH2)."""

    _attr_icon = "mdi:thermostat-alert"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="glowica_alarm",
            name="Głowica alarm",
            suffix="glowica_alarm",
        )

    def _raw(self) -> str | None:
        return self.head_value("alarm")


class BeroSensorAlarm(BeroRoomDeviceAlarm):
    """Alarm czujnika temperatury i wilgotności (BT5B/BT2)."""

    _attr_icon = "mdi:thermometer-alert"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="czujnik_alarm",
            name="Czujnik alarm",
            suffix="czujnik_alarm",
        )

    def _raw(self) -> str | None:
        return self.sensor_value("alarm")


class BeroRoomProblem(BeroRoomEntity, BinarySensorEntity):
    """Problem pokoju: suma alarmów głowicy i czujnika."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="problem", name="Problem", suffix="problem"
        )

    @property
    def is_on(self) -> bool:
        return alarm_active(self.head_value("alarm")) or alarm_active(
            self.sensor_value("alarm")
        )

    @property
    def extra_state_attributes(self) -> dict[str, bool]:
        head = to_int(self.head_value("alarm"), 0)
        sensor = to_int(self.sensor_value("alarm"), 0)
        return alarm_flags(head | sensor)


class BeroCentralBinarySensor(BeroCentralEntity, BinarySensorEntity):
    """Binarny stan centralki."""

    def __init__(self, coordinator: BeroCoordinator, description: CentralBinary) -> None:
        super().__init__(
            coordinator,
            key=f"binary_{description.register}",
            name=description.name,
            suffix=description.key,
        )
        self._description = description
        self._attr_icon = description.icon
        if description.device_class is not None:
            self._attr_device_class = description.device_class
        self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return to_int(self.central_value(self._description.register), 0) != 0


class BeroCentralAlarm(BeroCentralEntity, BinarySensorEntity):
    """Alarm zbiorczy: zapalony, gdy dowolne urządzenie lub centralka zgłasza alarm."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:alert-octagon"

    def __init__(self, coordinator: BeroCoordinator) -> None:
        super().__init__(
            coordinator,
            key="alarm_zbiorczy",
            name="Alarm zbiorczy",
            suffix="alarm_zbiorczy",
        )

    def _room_by_sensor(self) -> dict[int, str]:
        """Czujnik vid → nazwa pokoju (z uwzględnieniem nadpisań mapy)."""
        out: dict[int, str] = {}
        for vid in self.coordinator.rooms:
            sensor_vid = self.coordinator.room_sensor_vid(vid)
            if sensor_vid is not None:
                out[sensor_vid] = self.coordinator.room_name(vid)
        return out

    def _sources(self) -> list[str]:
        """Aktywne alarmy w postaci „co i gdzie”."""
        coordinator = self.coordinator
        out: list[str] = []
        for vid, regs in sorted(coordinator.heads.items()):
            if not alarm_active(regs.get("alarm")):
                continue
            room_id = to_int(regs.get("room_id"), -1)
            room = (
                coordinator.room_name(ROOM_VID_MIN + room_id)
                if room_id >= 0
                else f"pokój {room_id}"
            )
            out.append(f"Głowica {vid} ({room}): {bit_names(regs.get('alarm'))}")
        by_sensor = self._room_by_sensor()
        for vid, regs in sorted(coordinator.sensors.items()):
            if not alarm_active(regs.get("alarm")):
                continue
            out.append(
                f"Czujnik {vid} ({by_sensor.get(vid, 'brak pokoju')}): "
                f"{bit_names(regs.get('alarm'))}"
            )
        for vid, regs in sorted(coordinator.rooms.items()):
            if to_int(regs.get("alarm"), 0) & ROOM_ALARM_WINDOW:
                out.append(f"{coordinator.room_name(vid)}: otwarte okno")
        for register, label in CENTRAL_ALARM_REGS.items():
            raw = to_int(coordinator.central.get(register), 0)
            if raw:
                out.append(f"Centralka: {label} (rejestr {register}={raw})")
        return out

    @property
    def is_on(self) -> bool:
        return bool(self._sources())

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        sources = self._sources()
        return {
            "liczba_alarmow": len(sources),
            "zrodla": sources,
        }


def bit_names(raw: str | None) -> str:
    """Nazwy zapalonych bitów alarmu, np. „bateria, brak łączności”."""
    flags = [name for name, on in alarm_flags(raw).items() if on]
    return ", ".join(flags) if flags else f"nieznany bit ({to_int(raw, 0)})"
