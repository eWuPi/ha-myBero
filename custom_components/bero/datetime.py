"""Encje datetime (tryb urlopowy) integracji BERO."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BeroCoordinator
from .decode import holiday_error, to_int
from .entity import BeroCentralEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class CentralDatetime:
    register: str
    key: str
    name: str
    icon: str


CENTRAL_DATETIMES: tuple[CentralDatetime, ...] = (
    CentralDatetime(
        register="holiday_start",
        key="urlop_od_data",
        name="Urlop od (data)",
        icon="mdi:calendar-start",
    ),
    CentralDatetime(
        register="holiday_stop",
        key="urlop_do_data",
        name="Urlop do (data)",
        icon="mdi:calendar-end",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: BeroCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            BeroCentralDatetime(coordinator, description)
            for description in CENTRAL_DATETIMES
        ]
    )


class BeroCentralDatetime(BeroCentralEntity, DateTimeEntity):
    """Data początku/końca urlopu w centralce."""

    def __init__(self, coordinator: BeroCoordinator, description: CentralDatetime) -> None:
        super().__init__(
            coordinator,
            key=f"datetime_{description.register}",
            name=description.name,
            suffix=description.key,
        )
        self._description = description
        self._attr_icon = description.icon

    @property
    def native_value(self) -> datetime:
        """Data z centralki; przy braku (0) sensowna wartość startowa.

        Wybór daty w HA wymaga istniejącej wartości — bez niej kontrolki
        w karcie encji są puste i nie da się ustawić godziny.
        """
        stamp = to_int(self.central_value(self._description.register), 0)
        if stamp > 0:
            return dt_util.as_local(dt_util.utc_from_timestamp(stamp))
        return self._default_value()

    def _default_value(self) -> datetime:
        base = dt_util.now().replace(minute=0, second=0, microsecond=0)
        if self._description.register == "holiday_start":
            return base
        return base + timedelta(days=1)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        stamp = to_int(self.central_value(self._description.register), 0)
        return {"ustawione_w_centralce": stamp > 0}

    async def async_set_value(self, value: datetime) -> None:
        stamp = int(value.timestamp())
        start = to_int(self.central_value("holiday_start"), 0)
        stop = to_int(self.central_value("holiday_stop"), 0)
        error = holiday_error(self._description.register, stamp, start, stop)
        if error:
            raise ServiceValidationError(error)
        await self.coordinator.async_write(
            [(0, self._description.register, str(stamp))]
        )
