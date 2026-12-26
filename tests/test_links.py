import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location(
    "check_links", ROOT / ".github" / "scripts" / "check_links.py"
)
check_links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_links)


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.requests += 1
            if self.path == "/garbage":
                self.wfile.write(b"not http\r\n")
                return
            status = int(self.path[1:])
            if status == 503 and self.server.requests > 1:
                status = 200
            self.send_response(status)
            self.end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        http.requests = 0
        threading.Thread(target=http.serve_forever, daemon=True).start()
        yield http
        http.shutdown()


@pytest.mark.parametrize(
    ("status", "expected"),
    [(200, "ok"), (403, "unclear"), (404, "broken"), (500, "broken"), (503, "ok")],
)
def test_answers(server, status, expected):
    url = f"http://127.0.0.1:{server.server_port}/{status}"
    assert check_links.check(url, pause=0)[0] == expected


def test_site_that_does_not_answer_is_broken():
    assert check_links.check("http://127.0.0.1:1/", attempts=1)[0] == "broken"


def test_answer_that_is_not_http_is_broken(server):
    url = f"http://127.0.0.1:{server.server_port}/garbage"
    assert check_links.check(url, attempts=1)[0] == "broken"


def test_addresses_inside_commands_are_checked():
    source = "<code>curl -fsSL https://a.example/i.sh | bash\nirm https://a.example/i.ps1 | iex</code>"
    assert check_links.external_links(source) == [
        "https://a.example/i.sh",
        "https://a.example/i.ps1",
    ]
    page = check_links.external_links((ROOT / "index.html").read_text(encoding="utf-8"))
    assert {"https://claude.ai/install.sh", "https://claude.ai/install.ps1"} <= set(page)


def test_every_external_link_is_found_once():
    source = (
        '<a href="https://a.example">1</a><a href="https://a.example">2</a><a href="#x">3</a>'
        '<meta property="og:image" content="https://b.example/i.png"><link href="./c.svg">'
    )
    assert check_links.external_links(source) == ["https://a.example", "https://b.example/i.png"]
    assert len(check_links.external_links((ROOT / "index.html").read_text(encoding="utf-8"))) >= 7
