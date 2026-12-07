"""Integracja BERO z Home Assistant."""
from __future__ import annotations

import logging

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .api import BeroApi, BeroAuthError, BeroConnectionError, BeroError
from .const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
    DOCUMENTATION_URL,
    DOMAIN,
)
from .coordinator import BeroCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Tworzy klienta, koordynator i encje."""
    session = aiohttp.ClientSession()
    api = BeroApi(
        session,
        entry.data[CONF_HOST],
        int(entry.data.get(CONF_PORT, 80)),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    coordinator = BeroCoordinator(hass, entry, api)

    try:
        access = await api.async_get_accesslevel()
        if access < 0:
            raise ConfigEntryAuthFailed("Centralka odrzuciła dane logowania")
        coordinator.access_level = access
    except BeroAuthError as err:
        await session.close()
        raise ConfigEntryAuthFailed("Błędne dane logowania do centralki BERO") from err
    except BeroConnectionError as err:
        await session.close()
        raise ConfigEntryNotReady(f"Brak łączności z centralką BERO: {err}") from err
    except BeroError as err:
        await session.close()
        raise ConfigEntryNotReady(str(err)) from err

    try:
        await coordinator.async_load_meta()
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await session.close()
        raise

    registry = dr.async_get(hass)
    # DeviceInfo jest dataclassą; `**device_info` (przez keys()) jest przestarzałe od 2027.12
    central_device = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        **coordinator.central_device_info.as_dict(),
    )
    coordinator.central_device_id = central_device.id

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Link „Więcej o urządzeniu" w karcie urządzenia — także dla urządzeń,
    # które są już w rejestrze (HA sam ich nie nadpisuje).
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if device.configuration_url != DOCUMENTATION_URL:
            registry.async_update_device(device.id, configuration_url=DOCUMENTATION_URL)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    async def _close(event: Event) -> None:
        await session.close()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _close)
    )
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Pozwala usunąć urządzenie-sierotę (np. pokój/czujnik po zmianie konfiguracji).

    Encje działające urządzenia są usuwane razem z wpisem tylko wtedy, gdy żadna
    z nich nie jest już przez integrację tworzona — o to dba rejestr encji.
    """
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Wyrejestrowuje encje i zamyka sesję."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator: BeroCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.api.close()
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Przeładowanie po zmianie opcji."""
    await hass.config_entries.async_reload(entry.entry_id)
