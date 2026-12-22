from app import safe, store
from app.config import settings


def test_errors_lose_urls():
    text = "Server error '503' for url 'https://calendar.example/ical/SECRET/basic.ics'"
    assert "SECRET" not in safe.redact(text) and "<url>" in safe.redact(text)


def test_store_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    store.set_id("x", "a", True)
    store.set_id("x", "b", True)
    store.set_id("x", "b", False)
    assert store.read_ids("x") == {"a"} and store.read_ids("none") == set()
