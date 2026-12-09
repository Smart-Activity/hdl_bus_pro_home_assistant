"""Regression tests for HDL gateway selection, transport and startup."""
import asyncio
import socket
from pathlib import Path
from types import MappingProxyType
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from homeassistant import config_entries, loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, PlatformNotReady
from homeassistant.setup import async_setup_component

from custom_components.buspro import (
    async_migrate_entry,
    async_remove_entry,
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.buspro import binary_sensor, climate, cover, light, sensor, switch
from custom_components.buspro.config_flow import ConfigFlow
from custom_components.buspro.const import DOMAIN
from custom_components.buspro.pybuspro.core.telegram import Telegram
from custom_components.buspro.pybuspro.helpers.enums import OperateCode
from custom_components.buspro.pybuspro.helpers.telegram_helper import TelegramHelper


@pytest_asyncio.fixture
async def hass(tmp_path):
    instance = HomeAssistant(str(tmp_path))
    instance.config_entries = config_entries.ConfigEntries(instance, {})
    await async_setup(instance, {})
    yield instance
    instance.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await instance.async_block_till_done()


def add_entry(hass, host, port, gateway=None):
    data = {"host": host, "port": port}
    if gateway:
        data["gateway"] = gateway
    entry = config_entries.ConfigEntry(
        domain=DOMAIN,
        data=data,
        discovery_keys=MappingProxyType({}),
        minor_version=1,
        options={},
        pref_disable_new_entities=False,
        pref_disable_polling=False,
        source=config_entries.SOURCE_USER,
        subentries_data=None,
        title="Buspro",
        unique_id=gateway,
        version=2 if gateway else 1,
    )
    hass.config_entries._entries[entry.entry_id] = entry
    return entry


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return sock.getsockname()[1]


async def add_lights(hass, address="1.7.1", gateway=None):
    info = {"name": "Kitchen"}
    if gateway:
        info["gateway"] = gateway
    config = light.PLATFORM_SCHEMA({"platform": DOMAIN, "devices": {address: info}})
    add = Mock()
    await light.async_setup_platform(hass, config, add)
    return add.call_args.args[0][0]


def channel_response():
    telegram = Telegram()
    telegram.operate_code = OperateCode.SingleChannelControlResponse
    telegram.source_address = (1, 7)
    telegram.target_address = (200, 200)
    telegram.payload = [1, 1, 80]
    return TelegramHelper().build_send_buffer(telegram)


async def deliver(hass, sender, port):
    # Let the event loop consume the datagram and run the entity update task.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.bind((sender, 0))
        except OSError:
            # macOS does not automatically alias the entire 127/8 block.
            module = next(iter(hass.data[DOMAIN].values()))
            client = module.hdl.network_interface.udp_client
            client._listener.datagram_received(channel_response(), (sender, port))
        else:
            sock.sendto(channel_response(), ("127.0.0.1", port))
            await asyncio.sleep(0.01)
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_migration_legacy_entity_id_and_light_retry(hass):
    entry = add_entry(hass, "127.0.0.1", free_port())
    assert await async_migrate_entry(hass, entry)
    assert entry.data["gateway"] == entry.unique_id == "default"
    with pytest.raises(PlatformNotReady, match="default"):
        await add_lights(hass)
    assert await async_setup_entry(hass, entry)
    entity = await add_lights(hass)
    assert entity.unique_id == "(1, 7)-1"
    assert entity.available


@pytest.mark.asyncio
async def test_isolation_and_reload(hass):
    port = free_port()
    a = add_entry(hass, "127.0.0.1", port, "default")
    b = add_entry(hass, "127.0.0.2", port, "wireless")
    await asyncio.gather(async_setup_entry(hass, a), async_setup_entry(hass, b))
    with pytest.raises(HomeAssistantError, match="Specify gateway"):
        await add_lights(hass)
    with pytest.raises(PlatformNotReady, match="enabled gateway IDs: default, wireless"):
        await add_lights(hass, gateway="missing")
    left = await add_lights(hass, gateway="default")
    right = await add_lights(hass, gateway="wireless")
    assert left.unique_id == "(1, 7)-1"
    assert right.unique_id == "wireless:(1, 7)-1"

    for entity in (left, right):
        entity.hass = hass
        entity.async_write_ha_state = Mock()
        await entity.async_added_to_hass()

    await deliver(hass, "127.0.0.1", port)
    assert left.brightness == 204
    assert right.brightness == 0
    await deliver(hass, "127.0.0.2", port)
    assert right.brightness == 204

    await async_unload_entry(hass, a)
    assert not left.available
    assert right.available
    left.async_write_ha_state.reset_mock()
    await deliver(hass, "127.0.0.1", port)
    assert not left.async_write_ha_state.called
    await async_setup_entry(hass, a)
    assert left.available
    left.async_write_ha_state.reset_mock()
    await deliver(hass, "127.0.0.1", port)
    left.async_write_ha_state.assert_called_once()

    left._call_on_remove_callbacks()
    assert not left._gateway.hdl._telegram_received_cbs
    assert len(right._gateway.hdl._telegram_received_cbs) == 1
    right._call_on_remove_callbacks()
    await async_unload_entry(hass, a)
    await async_remove_entry(hass, a)
    assert "default" not in hass.data[DOMAIN]
    assert right._gateway.connected


@pytest.mark.asyncio
async def test_bind_error_retries_and_port_is_released(hass):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 0))
        entry = add_entry(hass, "127.0.0.1", sock.getsockname()[1], "default")
        with pytest.raises(ConfigEntryNotReady):
            await async_setup_entry(hass, entry)
        with pytest.raises(PlatformNotReady):
            await add_lights(hass)
    await async_setup_entry(hass, entry)
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
    assert (await add_lights(hass)).available


@pytest.mark.asyncio
async def test_services_select_the_current_gateway(hass):
    first = add_entry(hass, "127.0.0.1", free_port(), "default")
    await async_setup_entry(hass, first)
    a = hass.data[DOMAIN]["default"].hdl.network_interface.udp_client
    a.send_message = AsyncMock()
    payload = {"address": [1, 7], "operate_code": [4, 78], "payload": [1, 100, 0, 3]}
    await hass.services.async_call(DOMAIN, "send_message", payload, blocking=True)
    a.send_message.assert_awaited_once()

    second = add_entry(hass, "127.0.0.2", free_port(), "wireless")
    await async_setup_entry(hass, second)
    b = hass.data[DOMAIN]["wireless"].hdl.network_interface.udp_client
    b.send_message = AsyncMock()
    with pytest.raises(HomeAssistantError, match="Specify gateway"):
        await hass.services.async_call(DOMAIN, "send_message", payload, blocking=True)
    await hass.services.async_call(
        DOMAIN, "send_message", {**payload, "gateway": "wireless"}, blocking=True
    )
    b.send_message.assert_awaited_once()
    a.send_message.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("platform", "devices"),
    [
        (cover, {"1.7.1": {"name": "Cover", "gateway": "wireless"}}),
        (switch, {"1.7.1": {"name": "Switch", "gateway": "wireless"}}),
        (sensor, [{"address": "1.7", "name": "Sensor", "type": "temperature", "gateway": "wireless"}]),
        (binary_sensor, [{"address": "1.7", "name": "Motion", "type": "motion", "gateway": "wireless"}]),
        (climate, [{"address": "1.7", "name": "Heating", "gateway": "wireless", "relay_address": "1.8.1"}]),
    ],
)
async def test_each_yaml_platform_selects_gateway(hass, platform, devices):
    first = add_entry(hass, "127.0.0.1", free_port(), "default")
    second = add_entry(hass, "127.0.0.2", free_port(), "wireless")
    await async_setup_entry(hass, first)
    setup = platform.PLATFORM_SCHEMA({"platform": DOMAIN, "devices": devices})
    add = Mock()
    with pytest.raises(PlatformNotReady, match="wireless"):
        await platform.async_setup_platform(hass, setup, add)
    add.assert_not_called()
    await async_setup_entry(hass, second)
    await platform.async_setup_platform(hass, setup, add)
    entity = add.call_args.args[0][0]
    assert entity._gateway.connected
    assert entity.available == (platform is not sensor)
    assert entity.unique_id.startswith("wireless:")
    if platform is cover:
        assert entity.is_closed is None
        assert entity.assumed_state


@pytest.mark.asyncio
async def test_config_flow_rejects_duplicate_ids_and_endpoints(hass):
    add_entry(hass, "127.0.0.1", 6000, "default")
    flow = ConfigFlow()
    flow.hass = hass
    flow.context = {"source": config_entries.SOURCE_USER}
    flow.flow_id = "test"
    result = await flow.async_step_user({"gateway": "default", "host": "127.0.0.2", "port": 6000})
    assert result["errors"] == {"gateway": "gateway_exists"}
    result = await flow.async_step_user({"gateway": "wireless", "host": "127.0.0.1", "port": 6000})
    assert result["errors"] == {"base": "endpoint_exists"}
    result = await flow.async_step_user({"gateway": "wireless", "host": "127.0.0.2", "port": 6000})
    assert result["type"] == "create_entry"
    assert result["data"]["gateway"] == "wireless"


@pytest.mark.asyncio
async def test_home_assistant_loads_two_yaml_blocks_with_same_address(hass, tmp_path):
    component_path = Path(__file__).resolve().parents[1] / "custom_components"
    (tmp_path / "custom_components").symlink_to(component_path, target_is_directory=True)
    loader.async_setup(hass)
    assert await async_load_base_functionality(hass)
    port = free_port()
    a = add_entry(hass, "127.0.0.1", port, "default")
    add_entry(hass, "127.0.0.2", port, "wireless")
    config = {
        "light": [
            {
                "platform": DOMAIN,
                "devices": {"1.7.1": {"name": "Wired Kitchen", "gateway": "default"}},
            },
            {
                "platform": DOMAIN,
                "devices": {"1.7.1": {"name": "Wireless Kitchen", "gateway": "wireless"}},
            },
        ]
    }
    assert await async_setup_component(hass, DOMAIN, config)
    assert await async_setup_component(hass, "light", config)
    await hass.async_block_till_done()
    assert hass.states.get("light.wired_kitchen").state == "off"
    assert hass.states.get("light.wireless_kitchen").state == "off"

    await deliver(hass, "127.0.0.1", port)
    assert hass.states.get("light.wired_kitchen").attributes["brightness"] == 204
    assert hass.states.get("light.wireless_kitchen").state == "off"

    new_port = free_port()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": a.entry_id}
    )
    from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

    form = FlowManagerIndexView(hass.config_entries.flow)._prepare_result_json(result)
    assert {field["name"] for field in form["data_schema"]} == {"host", "port"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": new_port}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert a.data["gateway"] == a.unique_id == "default"
    assert a.data["port"] == new_port
    assert hass.states.get("light.wired_kitchen").state == "on"
    assert hass.states.get("light.wireless_kitchen").state == "off"

    assert await hass.config_entries.async_unload(a.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("light.wired_kitchen").state == "unavailable"
    assert hass.states.get("light.wireless_kitchen").state == "off"


@pytest.mark.asyncio
async def test_top_level_yaml_gateway_preserves_implicit_selection(hass):
    config = {DOMAIN: {"host": "127.0.0.1", "port": free_port()}}
    from custom_components.buspro import CONFIG_SCHEMA

    assert await async_setup(hass, CONFIG_SCHEMA(config))
    entity = await add_lights(hass)
    assert entity.available
    assert entity.unique_id == "(1, 7)-1"


@pytest.mark.asyncio
async def test_explicit_yaml_gateway_added_after_initial_setup(hass):
    wired = add_entry(hass, "127.0.0.1", free_port(), "default")
    await async_setup_entry(hass, wired)
    with pytest.raises(PlatformNotReady, match="'draadloos'.*enabled gateway IDs: default"):
        await add_lights(hass, gateway="draadloos")

    payload = {
        "gateway": "draadloos",
        "address": [1, 7],
        "operate_code": [4, 78],
        "payload": [1, 100, 0, 3],
    }
    with pytest.raises(HomeAssistantError, match="'draadloos'.*enabled gateway IDs: default"):
        await hass.services.async_call(DOMAIN, "send_message", payload, blocking=True)

    wireless = add_entry(hass, "127.0.0.2", free_port(), "draadloos")
    await async_setup_entry(hass, wireless)
    entity = await add_lights(hass, gateway="draadloos")
    assert entity.unique_id == "draadloos:(1, 7)-1"
    assert entity.available


@pytest.mark.asyncio
async def test_saved_http_host_is_normalized_before_start(hass, monkeypatch):
    from custom_components.buspro import BusproModule

    start = AsyncMock(side_effect=socket.gaierror(-2, "Name does not resolve"))
    monkeypatch.setattr(BusproModule, "start", start)
    entry = add_entry(hass, " http://192.168.0.250/ ", 6000, "default")
    with pytest.raises(ConfigEntryNotReady, match=r"default at 192\.168\.0\.250:6000"):
        await async_setup_entry(hass, entry)
    start.assert_awaited_once_with("192.168.0.250", 6000)


@pytest.mark.parametrize("value", ["", "http://192.168.0.250:6000", "http://router/admin"])
def test_invalid_gateway_host(value):
    import voluptuous as vol
    from custom_components.buspro.host import gateway_host

    with pytest.raises(vol.Invalid):
        gateway_host(value)


@pytest.mark.asyncio
async def test_gateway_forms_render_and_validate_before_saving(hass, monkeypatch):
    from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

    add_entry(hass, "192.168.0.250", 6000, "default")
    flow = ConfigFlow()
    flow.hass = hass
    flow.context = {"source": config_entries.SOURCE_USER}
    flow.flow_id = "test"

    async def resolve(host, port):
        if host == "bedraad.local":
            return "192.168.0.250"
        if host == "unknown.local":
            raise socket.gaierror(-2, "Name does not resolve")
        return host

    monkeypatch.setattr(flow, "_resolve", resolve)
    view = FlowManagerIndexView(hass.config_entries.flow)
    result = view._prepare_result_json(await flow.async_step_user())
    assert {field["name"] for field in result["data_schema"]} == {"gateway", "host", "port"}

    base = {"gateway": "draadloos", "port": 6000}
    result = await flow.async_step_user({**base, "host": "unknown.local"})
    assert result["errors"] == {"host": "cannot_resolve"}
    assert view._prepare_result_json(result)["data_schema"]
    result = await flow.async_step_user({**base, "host": "bedraad.local"})
    assert result["errors"] == {"base": "endpoint_exists"}
    result = await flow.async_step_user({**base, "host": " http://192.168.0.251/ "})
    assert result["data"] == {**base, "host": "192.168.0.251"}


@pytest.mark.asyncio
async def test_numeric_gateway_start_does_not_resolve_local_or_remote_host(hass, monkeypatch):
    async def create_endpoint(factory, *, local_addr, family):
        if local_addr[0] != "0.0.0.0":
            # Reproduce the resolver error an empty bind hostname can cause.
            raise socket.gaierror(-2, "Name does not resolve")
        assert local_addr == ("0.0.0.0", 6000)
        assert family == socket.AF_INET
        transport = Mock()
        protocol = factory()
        protocol.connection_made(transport)
        return transport, protocol

    getaddrinfo = AsyncMock(side_effect=socket.gaierror(-2, "Name does not resolve"))
    monkeypatch.setattr(hass.loop, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(hass.loop, "create_datagram_endpoint", create_endpoint)
    entry = add_entry(hass, "192.168.178.22", 6000, "default")
    assert await async_setup_entry(hass, entry)
    getaddrinfo.assert_not_awaited()
