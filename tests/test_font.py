import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import main
from app.config import settings

WEB = Path(__file__).parent.parent / "web"


def test_font_is_served_from_the_hub_even_when_signed_out(monkeypatch):
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "1234")
    css = (WEB / "style.css").read_text(encoding="utf-8")
    url = re.search(r'@font-face[^}]*url\("([^"]+)"\)', css).group(1)
    resp = TestClient(main.app).get(f"/{url}")
    assert resp.status_code == 200 and resp.content[:4] == b"wOF2"
    assert '"DM Sans"' in css.split("body {")[-1]
    assert (WEB / "fonts" / "OFL.txt").read_text(encoding="utf-8").startswith("Copyright")
