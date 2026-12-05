import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def server():
    payloads = {"/a": b"new", "/bad": b"x"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            data = payloads.get(self.path)
            self.send_response(200 if data is not None else 404)
            self.end_headers()
            self.wfile.write(data or b"missing")

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{http.server_port}", payloads
    http.shutdown()
    thread.join()
    http.server_close()
