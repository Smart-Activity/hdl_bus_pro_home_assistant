"""Shared lifecycle for Buspro YAML entities."""
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect


class BusproGatewayEntity:
    """Bind availability and callbacks to a single gateway."""

    def bind_gateway(self, gateway):
        self._gateway = gateway

    @property
    def available(self):
        return self._gateway.connected and super().available

    @callback
    def _gateway_changed(self):
        self.async_write_ha_state()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self._gateway.signal, self._gateway_changed)
        )

    def gateway_unique_id(self, legacy_id):
        return self._gateway.entity_unique_id(legacy_id)


class BusproDeviceEntity(BusproGatewayEntity):
    """Own subscriptions for a device and any auxiliary relay sensor."""

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_register_callbacks()
        for device in self._devices():
            self.async_on_remove(device.close)
            device.start()

    def _devices(self):
        return (self._device,)

    @callback
    def _gateway_changed(self):
        if self._gateway.connected:
            for device in self._devices():
                device.refresh_status()
        super()._gateway_changed()

    def register_device_callback(self, device, update_callback):
        device.register_device_updated_cb(update_callback)
        self.async_on_remove(lambda: device.unregister_device_updated_cb(update_callback))
