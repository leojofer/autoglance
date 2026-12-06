import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PAGES = Path(__file__).parent / "pages"


class FixtureServer:
    def __init__(self) -> None:
        self.hits: list[str] = []
        server = self

        class Handler(SimpleHTTPRequestHandler):
            def do_GET(self) -> None:
                server.hits.append(self.path)
                if self.path == "/redirect-to-secret":
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{server.port}/secret")
                    self.end_headers()
                elif self.path == "/forbidden":
                    self.send_response(403)
                    self.end_headers()
                elif self.path == "/slow":
                    time.sleep(5)
                    self.send_response(200)
                    self.end_headers()
                else:
                    super().do_GET()

            def log_message(self, *args: object) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(PAGES)))
        self.port = self.httpd.server_port
        self.base = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture(scope="session")
def server():
    s = FixtureServer()
    yield s
    s.httpd.shutdown()
