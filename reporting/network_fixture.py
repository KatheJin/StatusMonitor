"""Disposable HTTP fixture shared by the loopback dashboard and isolated acceptance."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import TCPServer, ThreadingMixIn
import threading
import time


class LoopbackServer(HTTPServer):
    """One connection at a time. Binding a numeric fixture must not do reverse DNS."""
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(1)
        return connection, address


class ConcurrentFixtureServer(ThreadingMixIn, LoopbackServer):
    daemon_threads = True


class Fixture(BaseHTTPRequestHandler):
    def do_HEAD(self):
        time.sleep({"/slow":0.55,"/timeout":5.3}.get(self.path,0))
        self.send_response(503 if self.path=="/down" else 200)
        self.end_headers()

    do_GET = do_HEAD

    def log_message(self, *args):
        pass


@contextmanager
def service(context=None, *, concurrent=False):
    server = ConcurrentFixtureServer if concurrent else LoopbackServer
    with server(("127.0.0.1",0),Fixture) as srv:
        if context:
            srv.socket=context.wrap_socket(srv.socket,server_side=True)
        thread=threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":0.05},daemon=True)
        thread.start()
        try:
            yield f"{'https' if context else 'http'}://127.0.0.1:{srv.server_port}"
        finally:
            srv.shutdown()
            thread.join()
