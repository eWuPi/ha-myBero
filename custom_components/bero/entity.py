"""Bazowa encja integracji BERO."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import BeroCoordinator


class BeroEntity(CoordinatorEntity[BeroCoordinator]):
    """Encja powiązana z cyklem odpytywania centralki."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BeroCoordinator,
        *,
        key: str,
        name: str | None,
        object_id: str,
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(coordinator)
        self._attr_name = name
        self._attr_unique_id = coordinator.unique_id(key)
        self._attr_device_info = device_info
        # HA 2026 wylicza entity_id z nazwy, więc ustawiamy je wprost.
        platform = type(self).__module__.rsplit(".", 1)[-1]
        self.entity_id = f"{platform}.{object_id}"

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None


class BeroRoomEntity(BeroEntity):
    """Encja przypisana do pokoju (vid 100–119)."""

    def __init__(
        self,
        coordinator: BeroCoordinator,
        vid: int,
        *,
        key: str,
        name: str | None,
        suffix: str = "",
    ) -> None:
        slug = coordinator.room_slug(vid)
        object_id = coordinator.object_id(slug, suffix) if suffix else coordinator.object_id(slug)
        super().__init__(
            coordinator,
            key=f"room_{vid}_{key}",
            name=name,
            object_id=object_id,
            device_info=coordinator.room_device_info(vid),
        )
        self.vid = vid

    @property
    def room(self) -> dict[str, str]:
        return self.coordinator.rooms.get(self.vid, {})

    def room_value(self, register: str) -> str | None:
        return self.room.get(register)

    @property
    def head(self) -> dict[str, str] | None:
        return self.coordinator.room_head(self.vid)

    @property
    def sensor(self) -> dict[str, str] | None:
        return self.coordinator.room_sensor(self.vid)

    def head_value(self, register: str) -> str | None:
        head = self.head
        return head.get(register) if head else None

    def sensor_value(self, register: str) -> str | None:
        sensor = self.sensor
        return sensor.get(register) if sensor else None


class BeroCentralEntity(BeroEntity):
    """Encja centralki (przedrostek `<prefix>_centrala_`)."""

    def __init__(
        self,
        coordinator: BeroCoordinator,
        *,
        key: str,
        name: str | None,
        suffix: str,
    ) -> None:
        super().__init__(
            coordinator,
            key=f"central_{key}",
            name=name,
            object_id=coordinator.object_id("centrala", suffix),
            device_info=coordinator.central_device_info,
        )

    def central_value(self, register: str) -> str | None:
        return self.coordinator.central.get(register)
