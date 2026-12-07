"""Encje sensor integracji BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BeroCoordinator
from .decode import describe_tbl, to_float, to_int
from .entity import BeroCentralEntity, BeroRoomEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class CentralSensor:
    register: str
    key: str
    name: str
    device_class: SensorDeviceClass | None = None
    unit: str | None = None
    icon: str | None = None
    diagnostic: bool = True
    timestamp: bool = False
    # Daty urlopu pokazujemy jako ISO 8601 (np. 2026-12-20T10:00:00+01:00),
    # bo przy znaczniku czasu HA wyświetla „za 13 dni” / „13 dni temu”.
    iso_date: bool = False
    # Zegar centralki pokazujemy jako datę i godzinę, nie jako znacznik czasu
    # (HA renderowałby go jako „x minut temu”).
    clock: bool = False


CENTRAL_SENSORS: tuple[CentralSensor, ...] = (
    CentralSensor(
        register="device_soft_version",
        key="wersja_oprogramowania",
        name="Wersja oprogramowania",
        icon="mdi:chip",
    ),
    CentralSensor(
        register="device_hard_version",
        key="wersja_sprzetu",
        name="Wersja sprzętu",
        icon="mdi:memory",
    ),
    CentralSensor(
        register="eth_ip",
        key="adres_ip",
        name="Adres IP",
        icon="mdi:ip-network",
    ),
    CentralSensor(
        register="eth_mac",
        key="adres_mac",
        name="Adres MAC",
        icon="mdi:identifier",
    ),
    CentralSensor(
        register="accesslevel",
        key="poziom_dostepu",
        name="Poziom dostępu",
        icon="mdi:account-key",
    ),
    CentralSensor(
        register="datetime",
        key="czas_centralki",
        name="Czas centralki",
        icon="mdi:clock-outline",
        clock=True,
    ),
    CentralSensor(
        register="holiday_start",
        key="urlop_od",
        name="Urlop od",
        icon="mdi:calendar-start",
        iso_date=True,
        diagnostic=False,
    ),
    CentralSensor(
        register="holiday_stop",
        key="urlop_do",
        name="Urlop do",
        icon="mdi:calendar-end",
        iso_date=True,
        diagnostic=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []

    for vid in sorted(coordinator.rooms):
        has_head = coordinator.room_has_head(vid)
        sensor = coordinator.room_sensor(vid)
        if not has_head and sensor is None:
            # Pusty pokój: żadnych encji merytorycznych, tylko ID pokoju
            # (domyślnie wyłączone) — dzięki temu urządzenie istnieje w HA
            # i widać jego „Pokój ID <vid>".
            entities.append(BeroRoomId(coordinator, vid))
            continue
        entities.append(BeroRoomTemperature(coordinator, vid))
        if has_head:
            entities.append(BeroRoomTargetTemperature(coordinator, vid))
            if sensor is not None:
                # W pokoju są dwa termometry: czujnik BT5B i głowica TH2 (vtemp).
                # Osobna encja tylko wtedy, gdy oba istnieją — inaczej dublowałaby
                # „Temperaturę" pokoju tą samą liczbą.
                entities.append(BeroRoomHeadTemperature(coordinator, vid))
        if sensor is not None:
            # BT2 nie raportuje wilgotności (rh puste) — wtedy jej nie tworzymy.
            if str(sensor.get("rh", "")).strip():
                entities.append(BeroRoomHumidity(coordinator, vid))
            entities.append(BeroRoomSensorBattery(coordinator, vid))
            entities.append(BeroRoomSensorSignal(coordinator, vid))
        if has_head:
            entities.append(BeroRoomValve(coordinator, vid))
            entities.append(BeroRoomHeadBattery(coordinator, vid))
            entities.append(BeroRoomHeadSignal(coordinator, vid))
            entities.append(BeroRoomSchedule(coordinator, vid))

    for description in CENTRAL_SENSORS:
        entities.append(BeroCentralSensor(coordinator, description))

    async_add_entities(entities)


class BeroRoomId(BeroRoomEntity, SensorEntity):
    """ID pokoju w centralce (vid) — jedyna encja pustego pokoju.

    Domyślnie wyłączona: pokój bez głowicy i bez czujnika nie ma czym
    sterować, więc w HA ma tylko informację identyfikacyjną.
    """

    _attr_icon = "mdi:identifier"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(coordinator, vid, key="id", name="ID pokoju", suffix="id")

    @property
    def native_value(self) -> int:
        return self.vid


class BeroRoomTemperature(BeroRoomEntity, SensorEntity):
    """Temperatura bieżąca pokoju (czujnik BT5B, a bez czujnika — głowica)."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="temperatura",
            # Nazwa zależy od tego, co mierzy: czujnik BT5B/BT2 czy głowica TH2.
            name=(
                "Czujnik temperatura"
                if coordinator.room_sensor(vid) is not None
                else "Głowica temperatura"
            ),
            suffix=(
                "czujnik_temperatura"
                if coordinator.room_sensor(vid) is not None
                else "glowica_temperatura"
            ),
        )

    @property
    def native_value(self) -> float | None:
        # Zgodnie z aplikacją: temperatura pokoju pochodzi z czujnika, a nie z głowicy.
        value = to_float(self.sensor_value("temp"))
        if value is None:
            value = to_float(self.head_value("vtemp"))
        return value

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Skąd pochodzi liczba — czujnik BT5B/BT2 czy głowica TH2."""
        sensor_temp = to_float(self.sensor_value("temp"))
        head_temp = to_float(self.head_value("vtemp"))
        if sensor_temp is not None:
            source = "czujnik"
        elif head_temp is not None:
            source = "glowica"
        else:
            source = None
        return {
            "zrodlo": source,
            "czujnik_temp": sensor_temp,
            "glowica_vtemp": head_temp,
        }


class BeroRoomHeadTemperature(BeroRoomEntity, SensorEntity):
    """Temperatura mierzona przez głowicę TH2 (`vtemp`).

    Osobna encja tylko w pokojach, gdzie jest i czujnik, i głowica — wtedy
    `Temperatura` pokazuje pomiar czujnika, a ta encja pomiar głowicy (zwykle
    wyższy, bo głowica grzeje się od zaworu).
    """

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:thermometer-lines"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="temperatura_glowicy",
            name="Głowica temperatura",
            suffix="glowica_temperatura",
        )

    @property
    def native_value(self) -> float | None:
        return to_float(self.head_value("vtemp"))


class BeroRoomTargetTemperature(BeroRoomEntity, SensorEntity):
    """Temperatura zadana wyliczona przez centralkę."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:thermometer-check"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="temperatura_zadana",
            name="Temperatura zadana",
            suffix="temperatura_zadana",
        )

    @property
    def native_value(self) -> float | None:
        return to_float(self.room_value("temp"))


class BeroRoomHumidity(BeroRoomEntity, SensorEntity):
    """Wilgotność z czujnika pokoju."""

    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="wilgotnosc", name="Czujnik wilgotność", suffix="czujnik_wilgotnosc"
        )

    @property
    def native_value(self) -> float | None:
        return to_float(self.sensor_value("rh"))


class BeroRoomValve(BeroRoomEntity, SensorEntity):
    """Otwarcie zaworu głowicy w procentach."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:valve"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="otwarcie_zaworu",
            name="Głowica zawór",
            suffix="glowica_zawor",
        )

    @property
    def native_value(self) -> int | None:
        span = to_int(self.head_value("vpos_range"), 0)
        if span <= 0:
            return None
        minimum = to_int(self.head_value("vpos_min"), 0)
        position = to_int(self.head_value("vpos"), 0)
        return round((position - minimum) / span * 100)


class BeroRoomHeadBattery(BeroRoomEntity, SensorEntity):
    """Bateria głowicy."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="bateria_glowicy",
            name="Głowica bateria",
            suffix="glowica_bateria",
        )

    @property
    def native_value(self) -> int | None:
        raw = self.head_value("bat")
        return None if raw in (None, "") else to_int(raw)


class BeroRoomHeadSignal(BeroRoomEntity, SensorEntity):
    """Sygnał radiowy głowicy."""

    _attr_icon = "mdi:signal"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="sygnal_glowicy",
            name="Głowica sygnał",
            suffix="glowica_sygnal",
        )

    @property
    def native_value(self) -> int | None:
        raw = self.head_value("sig")
        return None if raw in (None, "") else to_int(raw)


class BeroRoomSensorBattery(BeroRoomEntity, SensorEntity):
    """Bateria czujnika pokoju."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="bateria_czujnika",
            name="Czujnik bateria",
            suffix="czujnik_bateria",
        )

    @property
    def native_value(self) -> int | None:
        raw = self.sensor_value("bat")
        return None if raw in (None, "") else to_int(raw)


class BeroRoomSensorSignal(BeroRoomEntity, SensorEntity):
    """Sygnał radiowy czujnika pokoju."""

    _attr_icon = "mdi:signal"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="sygnal_czujnika",
            name="Czujnik sygnał",
            suffix="czujnik_sygnal",
        )

    @property
    def native_value(self) -> int | None:
        raw = self.sensor_value("sig")
        return None if raw in (None, "") else to_int(raw)


class BeroRoomSchedule(BeroRoomEntity, SensorEntity):
    """Harmonogram tygodniowy (tekstowo)."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="harmonogram", name="Harmonogram", suffix="harmonogram"
        )

    @property
    def native_value(self) -> str | None:
        raw = self.room_value("tbl")
        return describe_tbl(raw) if raw else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"tbl": self.room_value("tbl")}


class BeroCentralSensor(BeroCentralEntity, SensorEntity):
    """Sensor centralki."""

    def __init__(self, coordinator: BeroCoordinator, description: CentralSensor) -> None:
        super().__init__(
            coordinator,
            key=f"sensor_{description.register}",
            name=description.name,
            suffix=description.key,
        )
        self._description = description
        if description.device_class is not None:
            self._attr_device_class = description.device_class
        if description.unit:
            self._attr_native_unit_of_measurement = description.unit
        if description.icon:
            self._attr_icon = description.icon
        if description.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self._description.clock:
            return {}
        stamp = to_int(self.central_value(self._description.register), 0)
        return {"znacznik_czasu": stamp} if stamp > 0 else {}

    @property
    def native_value(self) -> Any:
        raw = self.central_value(self._description.register)
        if raw in (None, ""):
            return None
        if self._description.iso_date:
            stamp = to_int(raw, 0)
            if stamp <= 0:
                return None
            return dt_util.as_local(dt_util.utc_from_timestamp(stamp)).isoformat()
        if self._description.clock:
            stamp = to_int(raw, 0)
            if stamp <= 0:
                return None
            moment = dt_util.as_local(dt_util.utc_from_timestamp(stamp))
            return moment.strftime("%Y-%m-%d %H:%M:%S")
        if self._description.timestamp:
            stamp = to_int(raw, 0)
            return dt_util.utc_from_timestamp(stamp) if stamp > 0 else None
        return raw
