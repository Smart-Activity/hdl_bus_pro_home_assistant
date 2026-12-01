"""Set up HDL Buspro gateways."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import config_validation as cv

from . import GATEWAY_ID, configured_gateways
from .const import CONF_GATEWAY, CONF_HOST, CONF_PORT, DEFAULT_GATEWAY, DOMAIN


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input=None):
        """Add a gateway with a stable YAML identifier."""
        errors = {}
        configured = configured_gateways(self.hass)
        if user_input is not None:
            gateway_id = user_input[CONF_GATEWAY]
            if gateway_id in configured:
                errors[CONF_GATEWAY] = "gateway_exists"
            elif self._endpoint_exists(user_input):
                errors["base"] = "endpoint_exists"
            else:
                await self.async_set_unique_id(gateway_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"Buspro ({gateway_id})", data=user_input)

        gateway_field = (
            vol.Required(CONF_GATEWAY)
            if configured
            else vol.Required(CONF_GATEWAY, default=DEFAULT_GATEWAY)
        )
        schema = vol.Schema({
            gateway_field: GATEWAY_ID,
            vol.Required(CONF_HOST): cv.string,
            vol.Required(CONF_PORT): cv.port,
        })
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


    def _endpoint_exists(self, data, exclude_entry=None):
        endpoint = (data[CONF_HOST].lower(), data[CONF_PORT])
        return any(
            (entry.data[CONF_HOST].lower(), entry.data[CONF_PORT]) == endpoint
            for entry in self._async_current_entries(include_ignore=False)
            if entry is not exclude_entry
        )

    async def async_step_reconfigure(self, user_input=None):
        """Change the endpoint without changing the gateway ID."""
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            if self._endpoint_exists(user_input, exclude_entry=entry):
                errors["base"] = "endpoint_exists"
            else:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): cv.string,
            vol.Required(CONF_PORT): cv.port,
        })
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or entry.data),
            errors=errors,
        )
