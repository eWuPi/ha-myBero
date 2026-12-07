"""Encje switch integracji BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import BeroPermissionError
from .const import DOMAIN, ROOM_VID_MIN, WND_CFG_REG
from .coordinator import BeroCoordinator
from .decode import to_int
from .entity import BeroCentralEntity, BeroRoomEntity

_LOGGER = logging.getLogger(__name__)


async def _write(coordinator: BeroCoordinator, values: list[tuple[int, str, str]]) -> None:
    """Zapis rejestru z czytelnym komunikatem, gdy brakuje uprawnień root."""
    try:
        await coordinator.async_write(values)
    except BeroPermissionError as err:
        raise HomeAssistantError(
            "Centralka BERO odrzuciła zapis — to ustawienie wymaga konta root "
            f"(accesslevel 2, zalogowano z poziomem {coordinator.access_level}). "
            f"Szczegóły: {err}"
        ) from err


@dataclass(frozen=True, kw_only=True)
class CentralSwitch:
    register: str
    key: str
    name: str
    icon: str


CENTRAL_SWITCHES: tuple[CentralSwitch, ...] = (
    CentralSwitch(
        register="holiday_en",
        key="tryb_urlopowy",
        name="Tryb urlopowy",
        icon="mdi:airplane-takeoff",
    ),
    CentralSwitch(
        register="remote_server",
        key="serwer_mybero",
        name="Połączenie z myBERO",
        icon="mdi:cloud",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = [
        BeroCentralSwitch(coordinator, description) for description in CENTRAL_SWITCHES
    ]
    # Wykrywanie otwartego okna jest ustawiane per pokój (bit w masce wnd_cfg).
    entities.extend(
        BeroRoomWindowSwitch(coordinator, vid)
        for vid in sorted(coordinator.rooms)
        if coordinator.room_has_head(vid)
    )
    async_add_entities(entities)


class BeroCentralSwitch(BeroCentralEntity, SwitchEntity):
    """Przełącznik centralki."""

    def __init__(self, coordinator: BeroCoordinator, description: CentralSwitch) -> None:
        super().__init__(
            coordinator,
            key=f"switch_{description.register}",
            name=description.name,
            suffix=description.key,
        )
        self._description = description
        self._attr_icon = description.icon

    @property
    def is_on(self) -> bool:
        return to_int(self.central_value(self._description.register), 0) != 0

    async def async_turn_on(self, **kwargs) -> None:
        await _write(self.coordinator, [(0, self._description.register, "1")])

    async def async_turn_off(self, **kwargs) -> None:
        await _write(self.coordinator, [(0, self._description.register, "0")])


class BeroRoomWindowSwitch(BeroRoomEntity, SwitchEntity):
    """Wykrywanie otwartego okna dla jednego pokoju (bit maski `wnd_cfg`).

    Maska: bit `room_vid - ROOM_VID_MIN` = pokój ma włączone wykrywanie
    (tak samo robi aplikacja myBERO przy zapisie `wnd_cfg`).
    """

    _attr_icon = "mdi:window-open-variant"

    def __init__(self, coordinator: BeroCoordinator, vid: int) -> None:
        super().__init__(
            coordinator,
            vid,
            key="switch_window",
            name="Wykrywanie okna",
            suffix="wykrywanie_okna",
        )
        self._bit = vid - ROOM_VID_MIN

    def _mask(self) -> int:
        return to_int(self.coordinator.central.get(WND_CFG_REG), 0)

    @property
    def is_on(self) -> bool:
        return bool(self._mask() & (1 << self._bit))

    async def _write_bit(self, enabled: bool) -> None:
        mask = self._mask()
        if enabled:
            mask |= 1 << self._bit
        else:
            mask &= ~(1 << self._bit)
        await _write(self.coordinator, [(0, WND_CFG_REG, str(mask))])

    async def async_turn_on(self, **kwargs) -> None:
        await self._write_bit(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._write_bit(False)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        return {
            "vid": self.vid,
            "bit": self._bit,
            "wnd_cfg": self._mask(),
            "prog_okna": self.coordinator.central.get("wnd_hist"),
            "czas_okna": self.coordinator.central.get("wnd_time"),
            # Zapis wnd_cfg to rejestr priv="wrrr" — przyjmuje go tylko konto root.
            "wymaga_konta_root": self.coordinator.access_level < 2,
        }
