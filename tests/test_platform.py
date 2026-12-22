from app import clock
from app.services.network import parse_ping, ping_command


def test_windows_ping_command():
    assert ping_command("1.1.1.1", 2, "win32") == ["ping", "-n", "1", "-w", "2000", "1.1.1.1"]


def test_linux_ping_command():
    assert ping_command("1.1.1.1", 2, "linux") == ["ping", "-c", "1", "-W", "2", "1.1.1.1"]


def test_windows_unreachable_reply_is_down():  # Windows exits 0 here
    out = "Reply from 10.0.0.1: Destination host unreachable."
    assert parse_ping(0, out, "win32")["up"] is False


def test_windows_latency():
    out = "Reply from 1.1.1.1: bytes=32 time<1ms TTL=57"
    assert parse_ping(0, out, "win32") == {"up": True, "latency_ms": 1.0}


def test_clock_uses_configured_zone():
    assert clock.now().tzinfo.key == "America/New_York"
