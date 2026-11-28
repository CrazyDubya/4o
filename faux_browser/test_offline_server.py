"""Run the real OfflineHandler on a local port; no mocks."""
import http.client
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SERVER = Path(__file__).with_name("offline_server.py")


@pytest.fixture()
def server(tmp_path):
    repo = tmp_path / "repo"
    for name in ("ok.example", "blocked.example", "soft.example"):
        (repo / "pages" / name).mkdir(parents=True)
        (repo / "pages" / name / "index.html").write_text(f"CONTENT-{name}")
    profile = tmp_path / "p.json"
    profile.write_text(json.dumps({
        "allowed_domains": ["ok.example"],
        "soft_allow_domains": ["soft.example"],
        "blocked_domains": ["blocked.example"],
    }))
    import socket
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), "--repo", str(repo), "--port", str(port),
         "--profile", str(profile)],
        cwd=tmp_path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        try:
            http.client.HTTPConnection("localhost", port, timeout=1).request("GET", "/")
            break
        except OSError:
            time.sleep(0.1)
    yield port
    proc.terminate()
    proc.wait(timeout=5)


def get(port, path):
    conn = http.client.HTTPConnection("localhost", port, timeout=3)
    conn.request("GET", path)
    resp = conn.getresponse()
    return resp.status, resp.read().decode()


def test_allowed_domain_is_served(server):
    assert get(server, "/pages/ok.example/index.html") == (200, "CONTENT-ok.example")


@pytest.mark.parametrize("path", [
    "/pages/blocked.example/index.html",
    "/%70ages/blocked.example/index.html",
    "/pages/%62locked.example/index.html",
    "/pages/ok.example/../blocked.example/index.html",
    "/pages/blocked.example/index.html?x=1",
])
def test_blocked_domain_is_denied_however_encoded(server, path):
    status, body = get(server, path)
    assert status == 403 and "CONTENT" not in body


@pytest.mark.parametrize("path", [
    "/pages/soft.example/index.html",
    "/%70ages/soft.example/index.html",
])
def test_soft_allow_domain_needs_approval(server, path):
    status, body = get(server, path)
    assert status == 403 and body == "Approval required"


def test_placeholder_escapes_path(server):
    status, body = get(server, "/nope<script>x</script>")
    assert status == 200
    assert "<script>" not in body
