"""SSRF guard: a local forward proxy that only connects to public addresses.

Chromium sends every request through it, including each redirect hop,
websockets and subresources, so the check runs per connection on the address
actually dialed. Playwright's `route` handlers can't do this: they never see
redirect hops.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Iterable
from urllib.parse import urlsplit

HEAD_LIMIT = 64 * 1024


def is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class EgressGuard:
    """Async context manager. `server` is the proxy URL to hand to Chromium.

    `allow_hosts` exempts exact host names from the address check. It exists
    for tests that serve fixtures from 127.0.0.1.
    """

    def __init__(self, allow_hosts: Iterable[str] = ()):
        self.allow_hosts = frozenset(allow_hosts)
        self.refused: dict[str, str] = {}
        """host -> why it was refused: `private`, `dns` or `connect`."""
        self.server = ""
        self._srv: asyncio.Server | None = None

    async def __aenter__(self) -> EgressGuard:
        self._srv = await asyncio.start_server(self._handle, "127.0.0.1", 0, limit=HEAD_LIMIT)
        port = self._srv.sockets[0].getsockname()[1]
        self.server = f"http://127.0.0.1:{port}"
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._srv
        self._srv.close()
        self._srv.close_clients()

    async def _resolve(self, host: str, port: int) -> str:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            raise Refused("dns") from None
        ips = [info[4][0] for info in infos]
        if host not in self.allow_hosts and not all(is_public(ip) for ip in ips):
            raise Refused("private")
        return ips[0]

    async def _dial(self, host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        try:
            ip = await self._resolve(host, port)
            return await asyncio.wait_for(asyncio.open_connection(ip, port), 10)
        except Refused as e:
            self.refused.setdefault(host, e.reason)
            raise
        except (OSError, TimeoutError):
            self.refused.setdefault(host, "connect")
            raise Refused("connect") from None

    async def _handle(self, client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        try:
            head = await client_r.readuntil(b"\r\n\r\n")
            request_line, _, rest = head.partition(b"\r\n")
            method, target, version = request_line.decode("latin-1").split(" ", 2)
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                up_r, up_w = await self._dial(host.strip("[]"), int(port))
                client_w.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:
                url = urlsplit(target)
                if not url.hostname:
                    raise Refused("bad request")
                up_r, up_w = await self._dial(url.hostname, url.port or 80)
                path = (url.path or "/") + (f"?{url.query}" if url.query else "")
                headers = [
                    h for h in rest.split(b"\r\n")
                    if h and not h.lower().startswith((b"proxy-connection:", b"connection:", b"keep-alive:"))
                ]
                # One request per upstream connection: Chromium may reuse a proxy
                # connection for another host, which we must check again.
                up_w.write(
                    f"{method} {path} {version}\r\n".encode("latin-1")
                    + b"\r\n".join(headers)
                    + b"\r\nConnection: close\r\n\r\n"
                )
        except Refused:
            client_w.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await _close(client_w)
            return
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError, ConnectionError):
            await _close(client_w)
            return
        await asyncio.gather(_pipe(client_r, up_w), _pipe(up_r, client_w))


async def _pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        await _close(w)


async def _close(w: asyncio.StreamWriter) -> None:
    w.close()
    try:
        await w.wait_closed()
    except (ConnectionError, OSError):
        pass
