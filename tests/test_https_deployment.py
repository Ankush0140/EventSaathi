import asyncio
from datetime import datetime
from ipaddress import ip_address, ip_network
import json
import os
from pathlib import Path
import shutil
import subprocess

import httpx
import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from backend.event import IST
from backend.main import create_app
from backend.setup_manager import bootstrap_manager
from backend.store import Store


PROXY = "172.30.238.2"
BACKEND = "172.30.238.3"
ROOT = Path(__file__).resolve().parents[1]


def test_https_compose_reserves_distinct_backend_and_proxy_addresses(tmp_path):
    docker = shutil.which("docker")
    if not docker or subprocess.run([docker, "compose", "version"], capture_output=True).returncode:
        pytest.skip("Docker Compose CLI is required to resolve the deployment configuration.")

    env_file = tmp_path / "compose.env"
    env_file.touch()
    result = subprocess.run(
        [docker, "compose", "--env-file", str(env_file), "-p", "eventsaathi-https-config-test",
         "-f", str(ROOT / "compose.https.yml"), "config", "--format", "json"],
        cwd=ROOT, check=True, capture_output=True, text=True,
        env={**os.environ, "EVENTSAATHI_HTTPS_HOST": "192.168.1.39",
             "EVENTSAATHI_HTTPS_BIND": "192.168.1.39", "EVENTSAATHI_TLS_DIR": str(tmp_path)},
    )
    config = json.loads(result.stdout)
    backend = config["services"]["eventsaathi"]
    proxy = config["services"]["proxy"]
    network = config["networks"]["backend"]
    addresses = {
        backend["networks"]["backend"]["ipv4_address"],
        proxy["networks"]["backend"]["ipv4_address"],
    }
    subnet = ip_network(network["ipam"]["config"][0]["subnet"])
    assert addresses == {BACKEND, PROXY}
    assert backend["networks"]["backend"]["ipv4_address"] == BACKEND
    assert proxy["networks"]["backend"]["ipv4_address"] == PROXY
    assert all(ip_address(value) in subnet for value in addresses)
    assert network["internal"] and set(backend["networks"]) == {"backend"}
    assert not backend.get("ports")
    assert backend["environment"]["EVENTSAATHI_AUTH_MODE"] == "https"
    assert backend["command"][backend["command"].index("--forwarded-allow-ips") + 1] == PROXY
    assert proxy["environment"]["EVENTSAATHI_HTTPS_HOST"] == "192.168.1.39"
    assert proxy["ports"][0]["host_ip"] == "192.168.1.39"
    caddyfile = (ROOT / "deploy" / "Caddyfile").read_text()
    assert "default_sni {$EVENTSAATHI_HTTPS_HOST}" in caddyfile
    assert "https://{$EVENTSAATHI_HTTPS_HOST} {" in caddyfile
    assert "tls /certs/fullchain.pem /certs/privkey.pem" in caddyfile


def test_https_requires_trusted_forwarding_and_preserves_login_csrf(tmp_path):
    path = tmp_path / "private.sqlite3"
    store = Store(path)
    store.initialize(datetime.now(IST))
    bootstrap_manager(store, "review-manager", "Review Manager", "local-test-password-only")
    app = ProxyHeadersMiddleware(create_app(path, auth_mode="https"), trusted_hosts=PROXY)
    forwarded = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "192.0.2.10"}

    async def check():
        for source in ("192.0.2.10", BACKEND, PROXY):
            transport = httpx.ASGITransport(app=app, client=(source, 45000))
            async with httpx.AsyncClient(transport=transport, base_url="http://event.test", headers=forwarded) as client:
                result = await client.get("/api/auth/csrf")
                if source != PROXY:
                    assert result.status_code == 403
                    continue
                assert result.is_success and "__Host-" in result.headers["set-cookie"]
                assert "Secure" in result.headers["set-cookie"]
                token = result.json()["csrf_token"]
            # The real browser's connection to the proxy is HTTPS and sends the secure cookie.
            async with httpx.AsyncClient(transport=transport, base_url="https://event.test", headers=forwarded,
                                         cookies=result.cookies) as client:
                credentials = {"username": "review-manager", "password": "local-test-password-only"}
                headers = {"X-CSRF-Token": token, "Origin": "https://wrong.test"}
                assert (await client.post("/api/auth/login", json=credentials, headers=headers)).status_code == 403
                headers["Origin"] = "https://event.test"
                session = await client.post("/api/auth/login", json=credentials, headers=headers)
                assert session.is_success
                cookie = session.headers["set-cookie"]
                assert "__Host-" in cookie and "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
                assert (await client.get("/api/events")).is_success

    asyncio.run(check())
