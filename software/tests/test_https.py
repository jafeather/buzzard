"""HTTPS pieces: the DNS updater (against a fake Cloudflare), certificate expiry for /diag, and
requests through nginx never counting as the TV."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_dns_update():
    spec = importlib.util.spec_from_file_location("dns_update", ROOT / "provision/files/dns-update.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeCloudflare:
    def __init__(self, records=None):
        self.records = records or []
        self.calls = []

    def __call__(self, token, method, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/zones?name="):
            return [{"id": "Z1"}] if path.endswith("=example.com") else []
        if method == "GET":
            return self.records
        if method == "POST":
            self.records = [{"id": "R1", **body}]
            return self.records[0]
        if method == "PUT":
            self.records = [{"id": "R1", **body}]
            return self.records[0]


def test_dns_record_created_then_left_alone_then_updated(monkeypatch):
    m = load_dns_update()
    cf = FakeCloudflare()
    monkeypatch.setattr(m, "api", cf)
    assert m.update("t", "abc12345.buzzard.example.com", "buzzard.example.com", "192.168.1.50") == "created"
    assert cf.records[0]["proxied"] is False and cf.records[0]["content"] == "192.168.1.50"
    # zone found by walking up from buzzard.example.com
    assert [c[1] for c in cf.calls[:2]] == ["/zones?name=buzzard.example.com", "/zones?name=example.com"]
    assert m.update("t", "abc12345.buzzard.example.com", "buzzard.example.com", "192.168.1.50") == "unchanged"
    assert m.update("t", "abc12345.buzzard.example.com", "buzzard.example.com", "10.0.0.7") == "updated"
    assert cf.records[0]["content"] == "10.0.0.7"


def test_no_zone_is_a_clear_error(monkeypatch):
    m = load_dns_update()
    monkeypatch.setattr(m, "api", lambda *a, **k: [])
    with pytest.raises(RuntimeError, match="Zone Read"):
        m.find_zone("t", "buzzard.nowhere.dev")


def test_https_info_reads_certificate_expiry(tmp_path, monkeypatch):
    from buzzard import diag
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "60",
                    "-subj", "/CN=abc12345.buzzard.example.com", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    dev = tmp_path / "device.json"
    dev.write_text(json.dumps({"id": "abc12345", "fqdn": "abc12345.buzzard.example.com"}))
    dns = tmp_path / "dns.json"
    dns.write_text(json.dumps({"ok": True, "ip": "192.168.1.50", "at": 0}))
    monkeypatch.setattr(diag, "DEVICE_INFO", dev)
    monkeypatch.setattr(diag, "CERT_FILE", cert)
    monkeypatch.setattr(diag, "DNS_STATUS", dns)
    info = diag.https_info()
    assert info["url"] == "https://abc12345.buzzard.example.com"
    assert info["ok"] and 58 <= info["days_left"] <= 60
    assert info["dns"]["ip"] == "192.168.1.50"
    dev.write_text(json.dumps({"id": "abc12345"}))            # HTTPS not set up
    assert diag.https_info() is None


def test_requests_through_nginx_never_count_as_the_tv(client):
    assert client.get("/api/pin").status_code == 200
    assert client.get("/api/pin", headers={"X-Forwarded-For": "192.168.1.9"}).status_code == 403
    svg = client.get("/api/connect-qr.svg?host=abc12345.buzzard.example.com&https=true")
    assert svg.status_code == 200
