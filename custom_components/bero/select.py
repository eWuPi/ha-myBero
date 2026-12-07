"""Encje select integracji BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BLOCK_OPTIONS, DOMAIN, HEATING_MODES, PRESETS, TRV_MODES
from .coordinator import BeroCoordinator
from .decode import build_tbl, decode_tbl, describe_tbl, to_int
from .entity import BeroCentralEntity, BeroRoomEntity

_LOGGER = logging.getLogger(__name__)

BLOCK_LABELS = {
    "brak": "brak",
    "stala": "stała",
    "1h": "1 godzina",
    "2h": "2 godziny",
}

TRV_LABELS = {
    "normalny": "Normalny",
    "zawsze_otwarte": "Zawsze otwarte",
    "zawsze_zamkniete": "Zawsze zamknięte",
}

HEATING_LABELS = {"zima": "Tryb zima", "lato": "Tryb lato"}

# trv_calib_day używa numeracji java.util.Calendar (1 = niedziela … 7 = sobota);
# potwierdzenie: centralka ma 7, a panel WWW pokazuje „Sobota".
CALIB_DAYS = {
    "niedziela": 1,
    "poniedzialek": 2,
    "wtorek": 3,
    "sroda": 4,
    "czwartek": 5,
    "piatek": 6,
    "sobota": 7,
}

DAY_LABELS = {
    "niedziela": "Niedziela",
    "poniedzialek": "Poniedziałek",
    "wtorek": "Wtorek",
    "sroda": "Środa",
    "czwartek": "Czwartek",
    "piatek": "Piątek",
    "sobota": "Sobota",
}


@dataclass(frozen=True, kw_only=True)
class CentralSelect:
    register: str
    key: str
    name: str
    icon: str
    options: dict[str, int]


CENTRAL_SELECTS: tuple[CentralSelect, ...] = (
    CentralSelect(
        register="trv_mode",
        key="tryb_glowic",
        name="Tryb głowic",
        icon="mdi:radiator",
        options=TRV_MODES,
    ),
    CentralSelect(
        register="heating_mode",
        key="tryb_ogrzewania",
        name="Tryb ogrzewania",
        icon="mdi:home-thermometer",
        options=HEATING_MODES,
    ),
    CentralSelect(
        register="trv_calib_day",
        key="dzien_kalibracji",
        name="Dzień kalibracji głowic",
        icon="mdi:calendar-clock",
        options=CALIB_DAYS,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SelectEntity] = []
    # Blokada presetu i poziom harmonogramu to ustawienia termostatu.
    for vid in sorted(coordinator.rooms):
        if not coordinator.room_has_head(vid):
            continue
        entities.append(BeroRoomBlock(coordinator, vid))
        entities.append(BeroRoomScheduleLevel(coordinator, vid))
    for description in CENTRAL_SELECTS:
        entities.append(BeroCentralSelect(coordinator, description))
    async_add_entities(entities)


class BeroRoomBlock(BeroRoomEntity, SelectEntity):
    """Blokada presetu (na stałe, 1 h, 2 h)."""

    _attr_icon = "mdi:timer-lock-outline"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator, vid, key="blokada", name="Blokada", suffix="blokada"
        )

    @property
    def _temp_pre(self) -> int:
        return to_int(self.room_value("temp_pre"), 0)

    @property
    def options(self) -> list[str]:
        return list(BLOCK_OPTIONS)

    @property
    def current_option(self) -> str | None:
        offset = self._temp_pre - (self._temp_pre % 4)
        for label, value in BLOCK_OPTIONS.items():
            if value == offset:
                return label
        return None

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        return {"temp_pre": self._temp_pre}

    async def async_select_option(self, option: str) -> None:
        offset = BLOCK_OPTIONS.get(option)
        if offset is None:
            return
        base = self._temp_pre % 4
        await self.coordinator.async_write_temp_pre(self.vid, base + offset)


class BeroRoomScheduleLevel(BeroRoomEntity, SelectEntity):
    """Poziom komfortu w harmonogramie tygodniowym."""

    _attr_icon = "mdi:calendar-edit"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="poziom_harmonogramu",
            name="Poziom harmonogramu",
            suffix="poziom_harmonogramu",
        )

    @property
    def options(self) -> list[str]:
        return list(PRESETS)

    def _week(self) -> list[int]:
        """Wszystkie sloty tygodnia (7 dni × 48 półgodzin) jako poziomy 0–3."""
        raw = self.room_value("tbl") or ""
        try:
            days = decode_tbl(raw)
        except Exception:
            return []
        return [slot for day in days for slot in day]

    def _counts(self) -> dict[str, int]:
        counts: dict[str, int] = dict.fromkeys(PRESETS, 0)
        for slot in self._week():
            if 0 <= slot < len(PRESETS):
                counts[PRESETS[slot]] += 1
        return counts

    @property
    def current_option(self) -> str | None:
        """Dominujący poziom tygodnia; `None` tylko gdy brak harmonogramu."""
        slots = self._week()
        if not slots:
            return None
        counts = self._counts()
        if not any(counts.values()):
            return None
        # Najczęstszy poziom; przy remisie wygrywa wyższy komfort.
        best = sorted(
            ((n, PRESETS.index(name)) for name, n in counts.items() if n),
            key=lambda item: (item[0], item[1]),
            reverse=True,
        )[0]
        return PRESETS[best[1]]

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Rozkład poziomów w tygodniu — żeby „mieszany" harmonogram był czytelny."""
        counts = self._counts()
        used = {name: n for name, n in counts.items() if n}
        return {
            "rozklad": used,
            "zgodny": len(used) <= 1,
            "opis_poniedzialku": describe_tbl(self.room_value("tbl") or ""),
        }

    async def async_select_option(self, option: str) -> None:
        if option not in PRESETS:
            return
        await self.coordinator.async_write(
            [(self.vid, "tbl", build_tbl(PRESETS.index(option)))]
        )


class BeroCentralSelect(BeroCentralEntity, SelectEntity):
    """Select centralki."""

    def __init__(self, coordinator: BeroCoordinator, description: CentralSelect) -> None:
        super().__init__(
            coordinator,
            key=f"select_{description.register}",
            name=description.name,
            suffix=description.key,
        )
        self._description = description
        self._attr_icon = description.icon
        self._labels = description.options

    @property
    def options(self) -> list[str]:
        if self._description.register == "trv_mode":
            return [TRV_LABELS.get(k, k) for k in self._labels]
        if self._description.register == "heating_mode":
            return [HEATING_LABELS.get(k, k) for k in self._labels]
        if self._description.register == "trv_calib_day":
            return [DAY_LABELS.get(k, k) for k in self._labels]
        return list(self._labels)

    @property
    def current_option(self) -> str | None:
        value = to_int(self.central_value(self._description.register), -1)
        for key, raw in self._labels.items():
            if raw == value:
                return self._label(key)
        return None

    def _label(self, key: str) -> str:
        if self._description.register == "trv_mode":
            return TRV_LABELS.get(key, key)
        if self._description.register == "heating_mode":
            return HEATING_LABELS.get(key, key)
        if self._description.register == "trv_calib_day":
            return DAY_LABELS.get(key, key)
        return key

    async def async_select_option(self, option: str) -> None:
        for key, value in self._labels.items():
            if self._label(key) == option:
                await self.coordinator.async_write(
                    [(0, self._description.register, str(value))]
                )
                return
