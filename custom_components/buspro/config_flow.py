"""Set up HDL Buspro gateways."""
import asyncio
import socket

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import config_validation as cv

from . import GATEWAY_ID, configured_gateways
from .const import CONF_GATEWAY, CONF_HOST, CONF_PORT, DEFAULT_GATEWAY, DOMAIN
from .host import gateway_host
from .pybuspro.transport.udp_client import resolve_gateway_ip


ENDPOINT_FIELDS = {
    vol.Required(CONF_HOST): cv.string,
    vol.Required(CONF_PORT): cv.port,
}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input=None):
        """Add a gateway with a stable YAML identifier."""
        errors = {}
        configured = configured_gateways(self.hass)
        if user_input is not None:
            gateway_id = user_input[CONF_GATEWAY].strip()
            try:
                GATEWAY_ID(gateway_id)
            except vol.Invalid:
                errors[CONF_GATEWAY] = "invalid_gateway"
            else:
                if gateway_id in configured:
                    errors[CONF_GATEWAY] = "gateway_exists"
                else:
                    endpoint, errors = await self._validate_endpoint(user_input)
                    if not errors:
                        await self.async_set_unique_id(gateway_id)
                        self._abort_if_unique_id_configured()
                        return self.async_create_entry(
                            title=f"Buspro ({gateway_id})",
                            data={**endpoint, CONF_GATEWAY: gateway_id},
                        )
        gateway_field = (
            vol.Required(CONF_GATEWAY)
            if configured
            else vol.Required(CONF_GATEWAY, default=DEFAULT_GATEWAY)
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({gateway_field: cv.string, **ENDPOINT_FIELDS}), user_input
            ),
            errors=errors,
        )

    async def _validate_endpoint(self, data, exclude_entry=None):
        try:
            host = gateway_host(data[CONF_HOST])
        except vol.Invalid:
            return {}, {CONF_HOST: "invalid_host"}
        port = data[CONF_PORT]
        try:
            ip = await self._resolve(host, port)
        except (socket.gaierror, TimeoutError):
            return {}, {CONF_HOST: "cannot_resolve"}

        for entry in self._async_current_entries(include_ignore=False):
            if entry is exclude_entry or entry.data[CONF_PORT] != port:
                continue
            try:
                existing_host = gateway_host(entry.data[CONF_HOST])
                existing_ip = await self._resolve(existing_host, port)
            except (vol.Invalid, socket.gaierror, TimeoutError):
                continue
            if existing_ip == ip:
                return {}, {"base": "endpoint_exists"}

        return {CONF_HOST: host, CONF_PORT: port}, {}

    async def _resolve(self, host, port):
        async with asyncio.timeout(5):
            return await resolve_gateway_ip(self.hass.loop, host, port)

    async def async_step_reconfigure(self, user_input=None):
        """Change the endpoint without changing the gateway ID."""
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            endpoint, errors = await self._validate_endpoint(user_input, exclude_entry=entry)
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=endpoint)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(ENDPOINT_FIELDS), user_input or entry.data
            ),
            errors=errors,
        )
