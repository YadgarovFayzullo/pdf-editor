"""Запуск uvicorn сразу на IPv4 и IPv6: uvicorn --host :: слушает только IPv6,
а частная сеть Railway может быть IPv6-only, при этом локально и в Docker нужен IPv4."""
import os
import socket

import uvicorn


def _sockets(port: int) -> list[socket.socket]:
    socks = []
    for family, host in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
        try:
            s = socket.socket(family, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.bind((host, port))
            s.set_inheritable(True)
            socks.append(s)
        except OSError:
            if family == socket.AF_INET:
                raise
    return socks


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    config = uvicorn.Config("app.main:create_app", factory=True)
    uvicorn.Server(config).run(sockets=_sockets(port))


if __name__ == "__main__":
    main()
