"""Tests for the config flow."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_ADDRESS
from homeassistant.data_entry_flow import FlowResultType

from custom_components.kingsmith import config_flow
from custom_components.kingsmith.config_flow import WalkingPadConfigFlow
from custom_components.kingsmith.const import SERVICE_UUID

from .conftest import ADDRESS


def info(address: str = ADDRESS, name: str = "KS-HC-BR2C", uuids=(SERVICE_UUID,)):
    return SimpleNamespace(address=address, name=name, service_uuids=list(uuids))


@pytest.fixture
def flow():
    f = WalkingPadConfigFlow()
    f.hass = MagicMock()
    f.context = {}
    f.async_set_unique_id = AsyncMock()
    f._set_confirm_only = MagicMock()  # needs a running hass in recent HA versions
    f._abort_if_unique_id_configured = MagicMock()
    f._async_current_ids = MagicMock(return_value=set())
    return f


async def test_bluetooth_discovery_asks_for_confirmation(flow):
    result = await flow.async_step_bluetooth(info())
    assert result["type"] == FlowResultType.FORM and result["step_id"] == "bluetooth_confirm"
    flow.async_set_unique_id.assert_awaited_once_with(ADDRESS)
    assert result["description_placeholders"] == {"name": "KS-HC-BR2C 5748"}


async def test_bluetooth_confirm_creates_entry(flow):
    await flow.async_step_bluetooth(info())
    result = await flow.async_step_bluetooth_confirm({})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "KS-HC-BR2C 5748"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_user_step_lists_unconfigured_pads(flow):
    seen = [
        info(),
        info("11:22:33:44:55:66", "Other", uuids=()),  # no FE00 service
        info("11:22:33:44:55:77", "Speaker"),  # FE00 but not a KS- device
        info("AA:BB:CC:DD:EE:FF"),  # already configured
    ]
    flow._async_current_ids.return_value = {"AA:BB:CC:DD:EE:FF"}
    with patch.object(config_flow, "async_discovered_service_info", return_value=seen):
        result = await flow.async_step_user()
    assert result["type"] == FlowResultType.FORM and result["step_id"] == "user"
    [schema_key] = result["data_schema"].schema
    assert list(result["data_schema"].schema[schema_key].container) == [ADDRESS]


async def test_user_step_aborts_when_nothing_found(flow):
    with patch.object(config_flow, "async_discovered_service_info", return_value=[]):
        result = await flow.async_step_user()
    assert result["type"] == FlowResultType.ABORT and result["reason"] == "no_devices_found"


async def test_user_step_creates_entry(flow):
    with patch.object(config_flow, "async_discovered_service_info", return_value=[info()]):
        await flow.async_step_user()
        result = await flow.async_step_user({CONF_ADDRESS: ADDRESS})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_options_flow_shows_the_current_weight_and_stores_a_new_one():
    from custom_components.kingsmith.config_flow import WalkingPadOptionsFlow

    flow = WalkingPadOptionsFlow()
    entry = MagicMock()
    entry.options = {"weight": 82.5}
    with patch.object(WalkingPadOptionsFlow, "config_entry", entry, create=True):
        form = await flow.async_step_init()
        assert form["type"] == FlowResultType.FORM and form["step_id"] == "init"
        [key] = form["data_schema"].schema
        assert key.default() == 82.5
        result = await flow.async_step_init({"weight": 90.0})
    assert result["type"] == FlowResultType.CREATE_ENTRY and result["data"] == {"weight": 90.0}


async def test_options_flow_defaults_to_70_kg():
    from custom_components.kingsmith.config_flow import WalkingPadOptionsFlow

    flow = WalkingPadOptionsFlow()
    entry = MagicMock()
    entry.options = {}
    with patch.object(WalkingPadOptionsFlow, "config_entry", entry, create=True):
        form = await flow.async_step_init()
    [key] = form["data_schema"].schema
    assert key.default() == 70.0


def test_weight_is_validated():
    import voluptuous as vol

    from custom_components.kingsmith.config_flow import WalkingPadOptionsFlow

    flow = WalkingPadOptionsFlow()
    entry = MagicMock()
    entry.options = {}
    schema = None
    with patch.object(WalkingPadOptionsFlow, "config_entry", entry, create=True):
        import asyncio

        schema = asyncio.run(flow.async_step_init())["data_schema"]
    assert schema({"weight": "75"}) == {"weight": 75.0}
    for bad in (5, 400, "abc"):
        with pytest.raises(vol.Invalid):
            schema({"weight": bad})


def test_flow_offers_the_options_flow():
    from custom_components.kingsmith.config_flow import WalkingPadOptionsFlow

    assert isinstance(WalkingPadConfigFlow.async_get_options_flow(MagicMock()), WalkingPadOptionsFlow)
