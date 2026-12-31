"""A web server for our own pages in Edge. Only this laptop can reach it, and only at an address
that holds a secret and changes with every start."""

import logging
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("flickcast.local")


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "flickCast", ""

    def name(self):
        """The part of the address after the secret, or None if this is not our own page asking."""
        start = f"/{self.server.secret}/"
        # Checking the host keeps out websites that point a name of theirs at this laptop.
        if self.headers.get("Host") != self.server.host or not self.path.startswith(start):
            self.send_error(404)
            return None
        return self.path[len(start):]

    def body(self, most=1000):
        return self.rfile.read(min(int(self.headers.get("Content-Length", 0)), most))

    def answer(self, data, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def done(self):
        """Nothing to say, but it worked."""
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, handler):
        self.secret = secrets.token_hex(16)
        super().__init__(("127.0.0.1", 0), handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}/{self.secret}/"

    def handle_error(self, request, client_address):
        log.debug("The page hung up: %s", sys.exc_info()[1])
