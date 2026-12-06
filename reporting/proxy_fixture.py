"""One disposable HTTP CONNECT or SOCKS5 fixture scoped to a single owned loopback service."""
from contextlib import contextmanager
from select import select
import socket
from socketserver import StreamRequestHandler, TCPServer
import threading
from time import monotonic
from urllib.parse import urlsplit


@contextmanager
def proxy_service(scheme, target):
    url = urlsplit(target)
    if scheme not in {"http", "socks5h"} or url.hostname != "127.0.0.1" or not url.port:
        raise ValueError("Expected one owned loopback target")
    port = url.port

    class Handler(StreamRequestHandler):
        timeout = 1
        rbufsize = 0

        def handle(self):
            # A slow local client must not extend the fixture by drip-feeding headers.
            limit = threading.Timer(6, self.expire)
            limit.daemon = True
            limit.start()
            try:
                self.tunnel()
            except (OSError, ValueError, IndexError):
                return
            finally:
                limit.cancel()

        def expire(self):
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        def read_exact(self, size):
            data = self.rfile.read(size)
            while data and len(data) < size:
                part = self.rfile.read(size - len(data))
                if not part:
                    break
                data += part
            if len(data) != size:
                raise ValueError("Incomplete handshake")
            return data

        def tunnel(self):
            if scheme == "http":
                line = self.rfile.readline(256)
                if line != f"CONNECT fixture.invalid:{port} HTTP/1.1\r\n".encode():
                    self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                    return
                for _ in range(12):
                    if self.rfile.readline(512) == b"\r\n":
                        break
                else:
                    return
            else:
                if self.read_exact(1) != b"\x05" or 0 not in self.read_exact(self.read_exact(1)[0]):
                    return
                self.wfile.write(b"\x05\x00")
                if self.read_exact(4) != b"\x05\x01\x00\x03":
                    return
                if self.read_exact(self.read_exact(1)[0]) != b"fixture.invalid" or int.from_bytes(self.read_exact(2), "big") != port:
                    return
            with socket.create_connection(("127.0.0.1", port), timeout=1) as target_socket:
                reply = b"HTTP/1.1 200 Connection established\r\n\r\n" if scheme == "http" else b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00"
                self.wfile.write(reply)
                sockets = [self.connection, target_socket]
                deadline, remaining = monotonic() + 5.5, 32768
                while remaining > 0 and monotonic() < deadline:
                    readable, _, _ = select(sockets, [], [], max(0, deadline - monotonic()))
                    for src in readable:
                        chunk = src.recv(min(4096, remaining))
                        if not chunk:
                            return
                        sockets[1 - sockets.index(src)].sendall(chunk)
                        remaining -= len(chunk)

    with TCPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 6
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        try:
            yield f"{scheme}://127.0.0.1:{server.server_address[1]}"
        finally:
            thread.join(timeout=0.5)
