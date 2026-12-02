"""Keep a device off the Bluetooth proxies it must not connect through.

Home Assistant picks the proxy itself each time a connection opens, from signal strength and how busy each
proxy is, and an integration cannot pin a device to one. What it can do is look at the path that would be
picked, hold the attempt back while that path is a blocked proxy, and check afterwards which proxy the link
really went through.

Why block a proxy at all: an attempt that fails through an ESP32 proxy can take that proxy's other
connections down with it. On 2026-12-02 a watch at the edge of the balcony proxies' range timed out there
five times, and each time, in the same tenth of a second, an EcoFlow battery on that proxy lost its link.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

CONF_BLOCKED_PROXIES = "blocked_proxies"

# What habluetooth scores an advertisement without a signal strength as.
_NO_RSSI = -127


def connectable_proxies(hass: HomeAssistant) -> dict[str, str]:
    """Map the source of every adapter or proxy that can hold a connection to its name.

    The source is what the options store: a proxy's name follows its device name, its source does not.
    """
    return {
        scanner.source: scanner.name or scanner.source
        for scanner in bluetooth.async_current_scanners(hass)
        if scanner.connectable
    }


def proxy_choices(hass: HomeAssistant, selected: list[str]) -> list[dict[str, str]]:
    """Options for the proxy picker, keeping a selected proxy that is offline right now."""
    proxies = connectable_proxies(hass)
    choices = [{"value": source, "label": f"{name} ({source})"} for source, name in sorted(proxies.items())]
    choices += [{"value": source, "label": f"{source} (offline)"} for source in selected if source not in proxies]
    return choices


def _rssi(path: Any) -> int:
    return path.advertisement.rssi or _NO_RSSI


def _has_free_slot(path: Any) -> bool:
    """Whether Home Assistant would use this path or pass it over for lack of a free connection slot."""
    if (connector := getattr(path.scanner, "connector", None)) is not None:
        return connector.can_connect()
    try:
        allocations = path.scanner.get_allocations()
    except AttributeError:
        return True
    return allocations is None or allocations.free > 0


def best_path(hass: HomeAssistant, address: str) -> Any | None:
    """The connection path Home Assistant would pick for this device right now.

    Mirrors habluetooth: strongest advertisement first, re-ranked by its own path score (which penalises a
    proxy for recent failures and connections in flight), then the first with a free slot.
    """
    paths = sorted(
        bluetooth.async_scanner_devices_by_address(hass, address, connectable=True), key=_rssi, reverse=True
    )
    if len(paths) > 1:
        rssi_diff = _rssi(paths[0]) - _rssi(paths[1])
        with suppress(AttributeError):
            paths = sorted(paths, key=lambda path: path.score_connection_path(rssi_diff), reverse=True)
    return next((path for path in paths if _has_free_slot(path)), None)


def blocked_best_path(hass: HomeAssistant, address: str, blocked: frozenset[str]) -> str | None:
    """Name of the blocked proxy Home Assistant would connect through right now, or None if it is not one."""
    if not blocked or (path := best_path(hass, address)) is None:
        return None
    if path.scanner.source in blocked:
        return path.scanner.name or path.scanner.source
    return None


def connected_source(client: Any) -> str | None:
    """Source of the proxy or adapter a connected client went through, None if it cannot be told."""
    scanner = getattr(client, "_connected_scanner", None)
    if (source := getattr(scanner, "source", None)) is not None:
        return source
    return getattr(getattr(client, "_backend", None), "_source", None)
