from .control import _ReadStatusOfChannels


class Device(object):
    def __init__(self, buspro, device_address, name=""):
        # device_address = (subnet_id, device_id, ...)

        self._device_address = device_address
        self._buspro = buspro
        self._name = name
        self.device_updated_cbs = []
        self._telegram_callbacks = []
        self._tasks = set()

    @property
    def name(self):
        return self._name

    def register_telegram_received_cb(self, telegram_received_cb, postfix=None):
        self._telegram_callbacks.append((telegram_received_cb, postfix))
        self._buspro.register_telegram_received_device_cb(telegram_received_cb, self._device_address, postfix)

    def unregister_telegram_received_cb(self, telegram_received_cb, postfix=None):
        self._telegram_callbacks.remove((telegram_received_cb, postfix))
        self._buspro.unregister_telegram_received_device_cb(telegram_received_cb, self._device_address, postfix)

    def close(self):
        """Remove telegram subscriptions and cancel pending device work."""
        for callback, postfix in tuple(self._telegram_callbacks):
            self.unregister_telegram_received_cb(callback, postfix)
        for task in self._tasks:
            task.cancel()

    def _schedule(self, coro):
        task = self._buspro.loop.create_task(coro)
        self._tasks.add(task)
        self._buspro.tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(self._buspro.tasks.discard)

    def register_device_updated_cb(self, device_updated_cb):
        """Register device updated callback."""
        self.device_updated_cbs.append(device_updated_cb)

    def unregister_device_updated_cb(self, device_updated_cb):
        """Unregister device updated callback."""
        self.device_updated_cbs.remove(device_updated_cb)

    async def _device_updated(self):
        for device_updated_cb in self.device_updated_cbs:
            await device_updated_cb(self)

    async def _send_telegram(self, telegram):
        if self._buspro.started:
            await self._buspro.network_interface.send_telegram(telegram)

    # async def _send_control(self, control):
    #     await self._buspro.network_interface.send_control(control)

    def _call_device_updated(self):
        self._schedule(self._device_updated())

    def _call_read_current_status_of_channels(self, run_from_init=False):

        async def read_current_state_of_channels():
            if run_from_init:
                await asyncio.sleep(3)

            read_status_of_channels = _ReadStatusOfChannels(self._buspro)
            read_status_of_channels.subnet_id, read_status_of_channels.device_id = self._device_address

            await read_status_of_channels.send()

        self._schedule(read_current_state_of_channels())
