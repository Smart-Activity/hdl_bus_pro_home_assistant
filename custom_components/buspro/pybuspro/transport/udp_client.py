"""Share a local HDL receive port while routing traffic by gateway IP."""
import asyncio
import socket
from ipaddress import IPv4Address
from weakref import WeakKeyDictionary


async def resolve_gateway_ip(loop, host, port):
    """Resolve the IPv4 destination used by the UDP transport."""
    try:
        return str(IPv4Address(host))
    except ValueError:
        addresses = await loop.getaddrinfo(
            host, port, family=socket.AF_INET, type=socket.SOCK_DGRAM
        )
        return addresses[0][4][0]


class _Listener(asyncio.DatagramProtocol):
    def __init__(self):
        self.transport = None
        self.clients = {}

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        client = self.clients.get(address[0])
        if client is None and len(self.clients) == 1:
            candidate = next(iter(self.clients.values()))
            if candidate.buspro.allow_unmatched_sender():
                client = candidate
        if client is not None:
            client.callback(data, address)

    def error_received(self, exc):
        for client in tuple(self.clients.values()):
            client.buspro.logger.warning("HDL UDP error: %s", exc)


class _Listeners:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.by_address = {}


class UDPClient:
    _by_loop = WeakKeyDictionary()

    def __init__(self, buspro, gateway_address_send_receive, callback):
        self.buspro = buspro
        self._remote, self._local = gateway_address_send_receive
        self.callback = callback
        self._listener = None
        self._remote_ip = None

    async def start(self):
        loop = self.buspro.loop
        remote_ip = await resolve_gateway_ip(loop, *self._remote)
        listeners = self._by_loop.get(loop)
        if listeners is None:
            listeners = self._by_loop[loop] = _Listeners()

        async with listeners.lock:
            listener = listeners.by_address.get(self._local)
            if listener is None:
                _, listener = await loop.create_datagram_endpoint(
                    _Listener, local_addr=self._local, family=socket.AF_INET
                )
                listeners.by_address[self._local] = listener
            if remote_ip in listener.clients:
                raise ValueError(f"HDL gateway {remote_ip}:{self._local[1]} is already connected")
            listener.clients[remote_ip] = self
            self._remote_ip = remote_ip
            self._listener = listener

    async def stop(self):
        if self._listener is None:
            return

        listeners = self._by_loop[self.buspro.loop]
        async with listeners.lock:
            listener = self._listener
            listener.clients.pop(self._remote_ip)
            self._listener = None
            if not listener.clients:
                listeners.by_address.pop(self._local)
                listener.transport.close()
                # Allow asyncio to release the socket before a config-entry reload.
                await asyncio.sleep(0)

    async def send_message(self, message):
        if self._listener is None:
            raise OSError("HDL Buspro connection is closed")
        self._listener.transport.sendto(message, (self._remote_ip, self._remote[1]))
