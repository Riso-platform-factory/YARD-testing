"""Loopback-only fixture for the tour's GET and CONNECT requests."""

from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import select
import socket
import threading
from urllib.parse import urlsplit


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def record(self):
        with Path(f"proxy-{self.server.server_port}.log").open("a", encoding="utf-8") as log:
            print(self.command, self.path, file=log)

    def do_GET(self):
        self.record()
        target = urlsplit(self.path)
        if target.scheme != "http" or target.netloc != "127.0.0.1:8000":
            self.send_error(403)
            return
        path = target.path or "/"
        if target.query:
            path += "?" + target.query
        origin = HTTPConnection("127.0.0.1", 8000, timeout=10)
        try:
            origin.request("GET", path)
            response = origin.getresponse()
            body = response.read()
            self.send_response(response.status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Tour-Probe", "yard-http-private-response-header")
            self.end_headers()
            self.wfile.write(body)
        finally:
            origin.close()

    def do_CONNECT(self):
        self.record()
        if self.path != "example.com:443":
            self.send_error(403)
            return
        try:
            upstream = socket.create_connection(("example.com", 443), timeout=10)
        except OSError:
            self.send_error(502)
            return
        with upstream:
            self.connection.settimeout(15)
            upstream.settimeout(15)
            self.send_response_only(200, "Connection Established")
            self.end_headers()
            peer = {self.connection: upstream, upstream: self.connection}
            try:
                while True:
                    readable, _, _ = select.select(list(peer), [], [], 30)
                    if not readable:
                        return
                    for source in readable:
                        chunk = source.recv(65536)
                        if not chunk:
                            return
                        peer[source].sendall(chunk)
            except OSError:
                return


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8080), Proxy) as first:
        with ThreadingHTTPServer(("127.0.0.1", 8081), Proxy) as second:
            threading.Thread(target=second.serve_forever, daemon=True).start()
            first.serve_forever()
