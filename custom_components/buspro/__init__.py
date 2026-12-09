"""
Support for Buspro devices.

For more details about this component, please refer to the documentation at
https://home-assistant.io/...
"""

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, PlatformNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import CONF_GATEWAY, DEFAULT_GATEWAY, DOMAIN
from .host import gateway_host
from .pybuspro.buspro import Buspro

_LOGGER = logging.getLogger(__name__)

GATEWAY_ID = vol.Match(r"^[a-z0-9][a-z0-9_-]*\Z")

DEFAULT_SCENE_NAME = "BUSPRO SCENE"
DEFAULT_SEND_MESSAGE_NAME = "BUSPRO MESSAGE"

SERVICE_BUSPRO_SEND_MESSAGE = "send_message"
SERVICE_BUSPRO_ACTIVATE_SCENE = "activate_scene"
SERVICE_BUSPRO_UNIVERSAL_SWITCH = "set_universal_switch"

SERVICE_BUSPRO_ATTR_OPERATE_CODE = "operate_code"
SERVICE_BUSPRO_ATTR_ADDRESS = "address"
SERVICE_BUSPRO_ATTR_PAYLOAD = "payload"
SERVICE_BUSPRO_ATTR_SCENE_ADDRESS = "scene_address"
SERVICE_BUSPRO_ATTR_SWITCH_NUMBER = "switch_number"
SERVICE_BUSPRO_ATTR_STATUS = "status"

"""{ "address": [1,74], "scene_address": [3,5] }"""
SERVICE_BUSPRO_ACTIVATE_SCENE_SCHEMA = vol.Schema({
    vol.Optional(CONF_GATEWAY): GATEWAY_ID,
    vol.Required(SERVICE_BUSPRO_ATTR_ADDRESS): vol.Any([cv.positive_int]),
    vol.Required(SERVICE_BUSPRO_ATTR_SCENE_ADDRESS): vol.Any([cv.positive_int]),
})

"""{ "address": [1,74], "operate_code": [4,12], "payload": [1,75,0,3] }"""
SERVICE_BUSPRO_SEND_MESSAGE_SCHEMA = vol.Schema({
    vol.Optional(CONF_GATEWAY): GATEWAY_ID,
    vol.Required(SERVICE_BUSPRO_ATTR_ADDRESS): vol.Any([cv.positive_int]),
    vol.Required(SERVICE_BUSPRO_ATTR_OPERATE_CODE): vol.Any([cv.positive_int]),
    vol.Required(SERVICE_BUSPRO_ATTR_PAYLOAD): vol.Any([cv.positive_int]),
})

"""{ "address": [1,100], "switch_number": 100, "status": 1 }"""
SERVICE_BUSPRO_UNIVERSAL_SWITCH_SCHEMA = vol.Schema({
    vol.Optional(CONF_GATEWAY): GATEWAY_ID,
    vol.Required(SERVICE_BUSPRO_ATTR_ADDRESS): vol.Any([cv.positive_int]),
    vol.Required(SERVICE_BUSPRO_ATTR_SWITCH_NUMBER): vol.Any(cv.positive_int),
    vol.Required(SERVICE_BUSPRO_ATTR_STATUS): vol.Any(cv.positive_int),
})

CONFIG_SCHEMA = vol.Schema({
    DOMAIN: vol.Schema({
        vol.Required(CONF_HOST): gateway_host,
        vol.Required(CONF_PORT): cv.port,
        vol.Optional(CONF_NAME, default=""): cv.string,
        vol.Optional(CONF_GATEWAY, default=DEFAULT_GATEWAY): GATEWAY_ID,
    })
}, extra=vol.ALLOW_EXTRA)


def configured_gateways(hass):
    """Return configured gateway IDs even while their entries are starting."""
    runtime = hass.data.get(DOMAIN, {})
    result = {
        entry.data.get(CONF_GATEWAY, DEFAULT_GATEWAY): entry.entry_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.disabled_by is None
    }
    result.update({
        gateway_id: module.owner
        for gateway_id, module in runtime.items()
        if module.owner is None
    })
    return result


def _select_gateway(hass, config, *, wait_for_missing=False):
    configured = configured_gateways(hass)
    gateway_id = config.get(CONF_GATEWAY)
    if gateway_id is None:
        if not configured:
            raise PlatformNotReady("Waiting for an HDL Buspro gateway")
        if len(configured) != 1:
            raise HomeAssistantError("Specify gateway when multiple HDL Buspro gateways are configured")
        gateway_id = next(iter(configured))
    if gateway_id not in configured:
        known_ids = ", ".join(sorted(configured)) or "none"
        message = (
            f"HDL Buspro gateway '{gateway_id}' is not configured "
            f"(enabled gateway IDs: {known_ids}). Add or enable this gateway "
            "in Devices & services, or correct the gateway ID in YAML"
        )
        if wait_for_missing:
            raise PlatformNotReady(message)
        raise HomeAssistantError(message)
    module = hass.data.get(DOMAIN, {}).get(gateway_id)
    if module is None or not module.connected:
        raise PlatformNotReady(f"Waiting for HDL Buspro gateway {gateway_id}")
    return module


def platform_gateways(hass, devices):
    """Resolve all gateway references before constructing any devices."""
    return [_select_gateway(hass, config, wait_for_missing=True) for config in devices]


async def async_setup(hass: HomeAssistant, config: dict):
    """Register gateway-aware services and initialize legacy YAML setup."""
    hass.data.setdefault(DOMAIN, {})
    _register_services(hass)
    if DOMAIN not in config:
        return True

    data = config[DOMAIN]
    gateway_id = data[CONF_GATEWAY]
    entries = hass.config_entries.async_entries(DOMAIN)
    for entry in entries:
        try:
            entry_host = gateway_host(entry.data[CONF_HOST])
        except vol.Invalid:
            entry_host = None
        if (entry_host, entry.data[CONF_PORT]) == (data[CONF_HOST], data[CONF_PORT]):
            # An installed config entry owns this endpoint.
            return True
        if entry.data.get(CONF_GATEWAY, DEFAULT_GATEWAY) == gateway_id:
            _LOGGER.error("Duplicate HDL Buspro gateway ID: %s", gateway_id)
            return True
    module = BusproModule(hass, gateway_id, None)
    hass.data[DOMAIN][gateway_id] = module
    try:
        await module.start(data[CONF_HOST], data[CONF_PORT])
    except (OSError, ValueError):
        _LOGGER.exception("Could not start YAML HDL Buspro gateway %s", gateway_id)
        return False
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Assign the legacy ID to the first existing gateway."""
    if entry.version == 1:
        used = {
            other.data[CONF_GATEWAY]
            for other in hass.config_entries.async_entries(DOMAIN)
            if CONF_GATEWAY in other.data
        } | set(hass.data.get(DOMAIN, {}))
        gateway_id = DEFAULT_GATEWAY
        if gateway_id in used:
            gateway_id = f"gateway-{entry.entry_id.lower()}"
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_GATEWAY: gateway_id},
            unique_id=gateway_id, version=2,
            title=f"Buspro ({gateway_id})" if gateway_id != DEFAULT_GATEWAY else entry.title,
        )
    return entry.version == 2


async def async_setup_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Start only this config entry's gateway."""
    gateway_id = config_entry.data[CONF_GATEWAY]
    modules = hass.data.setdefault(DOMAIN, {})
    module = modules.get(gateway_id)
    if module is None:
        module = modules[gateway_id] = BusproModule(hass, gateway_id, config_entry.entry_id)
    if module.owner != config_entry.entry_id:
        _LOGGER.error("Duplicate HDL Buspro gateway ID: %s", gateway_id)
        return False

    try:
        host = gateway_host(config_entry.data[CONF_HOST])
    except vol.Invalid as err:
        raise ConfigEntryNotReady(
            f"Invalid host for HDL Buspro gateway {gateway_id}. Use Reconfigure "
            "to enter its IPv4 address and separate UDP port."
        ) from err

    port = config_entry.data[CONF_PORT]
    try:
        await module.start(host, port)
    except (OSError, ValueError) as err:
        raise ConfigEntryNotReady(
            f"Could not start HDL Buspro gateway {gateway_id} at {host}:{port}: {err}"
        ) from err
    return True


async def async_unload_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Disconnect this gateway while keeping its YAML entities bound for reload."""
    module = hass.data.get(DOMAIN, {}).get(config_entry.data[CONF_GATEWAY])
    if module is not None and module.owner == config_entry.entry_id:
        await module.stop()
    return True


async def async_remove_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Release a removed gateway's identifier."""
    modules = hass.data.get(DOMAIN, {})
    gateway_id = config_entry.data.get(CONF_GATEWAY, DEFAULT_GATEWAY)
    module = modules.get(gateway_id)
    if module is not None and module.owner == config_entry.entry_id:
        modules.pop(gateway_id)


class BusproModule:
    """A gateway and its independent telegram subscriptions."""

    def __init__(self, hass, gateway_id, owner):
        self.hass = hass
        self.gateway_id = gateway_id
        self.owner = owner
        self.hdl = Buspro(None, hass.loop)
        self.hdl.allow_unmatched_sender = self._single_gateway
        self._unsubscribe_stop = None

    def _single_gateway(self):
        return configured_gateways(self.hass) == {self.gateway_id: self.owner}

    @property
    def connected(self):
        return self.hdl.started

    @property
    def signal(self):
        return f"buspro_gateway_{self.gateway_id}"

    def entity_unique_id(self, legacy_id):
        if self.gateway_id == DEFAULT_GATEWAY:
            return legacy_id
        return f"{self.gateway_id}:{legacy_id}"

    async def start(self, host, port):
        self.hdl.gateway_address_send_receive = ((host, port), ("0.0.0.0", port))
        try:
            await self.hdl.start(state_updater=False)
        except BaseException:
            await self.hdl.stop()
            raise
        self._unsubscribe_stop = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._home_assistant_stop
        )
        async_dispatcher_send(self.hass, self.signal)

    async def _home_assistant_stop(self, event):
        self._unsubscribe_stop = None
        await self.stop()

    async def stop(self):
        if self._unsubscribe_stop is not None:
            self._unsubscribe_stop()
            self._unsubscribe_stop = None
        await self.hdl.stop()
        async_dispatcher_send(self.hass, self.signal)

    async def service_activate_scene(self, call):
        """Service for activatign a __scene"""
        # noinspection PyUnresolvedReferences
        from .pybuspro.devices.scene import Scene

        attr_address = call.data.get(SERVICE_BUSPRO_ATTR_ADDRESS)
        attr_scene_address = call.data.get(SERVICE_BUSPRO_ATTR_SCENE_ADDRESS)
        scene = Scene(self.hdl, attr_address, attr_scene_address, DEFAULT_SCENE_NAME)
        await scene.run()

    async def service_send_message(self, call):
        """Service for send an arbitrary message"""
        # noinspection PyUnresolvedReferences
        from .pybuspro.devices.generic import Generic

        attr_address = call.data.get(SERVICE_BUSPRO_ATTR_ADDRESS)
        attr_payload = call.data.get(SERVICE_BUSPRO_ATTR_PAYLOAD)
        attr_operate_code = call.data.get(SERVICE_BUSPRO_ATTR_OPERATE_CODE)
        generic = Generic(self.hdl, attr_address, attr_payload, attr_operate_code, DEFAULT_SEND_MESSAGE_NAME)
        await generic.run()

    async def service_set_universal_switch(self, call):
        # noinspection PyUnresolvedReferences
        from .pybuspro.devices.universal_switch import UniversalSwitch

        attr_address = call.data.get(SERVICE_BUSPRO_ATTR_ADDRESS)
        attr_switch_number = call.data.get(SERVICE_BUSPRO_ATTR_SWITCH_NUMBER)
        universal_switch = UniversalSwitch(
            self.hdl, attr_address, attr_switch_number, auto_start=False
        )

        status = call.data.get(SERVICE_BUSPRO_ATTR_STATUS)
        if status == 1:
            await universal_switch.set_on()
        else:
            await universal_switch.set_off()


def _register_services(hass):
    def handler(method):
        async def route(call):
            try:
                module = _select_gateway(hass, call.data)
            except PlatformNotReady as err:
                raise HomeAssistantError(str(err)) from err
            await method(module, call)
        return route

    for service, method, schema in (
        (SERVICE_BUSPRO_ACTIVATE_SCENE, BusproModule.service_activate_scene, SERVICE_BUSPRO_ACTIVATE_SCENE_SCHEMA),
        (SERVICE_BUSPRO_SEND_MESSAGE, BusproModule.service_send_message, SERVICE_BUSPRO_SEND_MESSAGE_SCHEMA),
        (SERVICE_BUSPRO_UNIVERSAL_SWITCH, BusproModule.service_set_universal_switch, SERVICE_BUSPRO_UNIVERSAL_SWITCH_SCHEMA),
    ):
        hass.services.async_register(DOMAIN, service, handler(method), schema=schema)
