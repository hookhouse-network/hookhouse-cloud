"""P10 phone view (30 Nov): the cloud pad carries the home-screen tags and an inline icon (no Worker change)."""
import base64

from engine import dashboard


def test_the_pad_opens_like_an_app_from_the_home_screen():
    head = dashboard._phone_head()
    assert "apple-mobile-web-app-capable content=yes" in head and "mobile-web-app-capable" in head
    assert "theme-color" in head and "apple-mobile-web-app-title content=HookHouse" in head
    icon = dashboard._phone_icon()
    assert icon.startswith("data:image/png;base64,") and f"apple-touch-icon href='{icon}'" in head
    png = base64.b64decode(icon.split(",", 1)[1])
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) < 8000              # small: it rides in every page copy
