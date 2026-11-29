from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "landing"
HTML = (ROOT / "index.html").read_text(encoding="utf-8")


def test_title_and_copy():
    assert "<title>MatchMind: football probabilities, locked before kickoff</title>" in HTML
    assert "Open MatchMind" in HTML
    assert "Football probabilities," in HTML
    assert "It is not betting advice" in HTML


def test_no_admin_or_ticket_links():
    lower = HTML.lower()
    assert "/admin" not in lower
    assert "ticket" not in lower
    assert "sporty" not in lower
    assert "password" not in lower


def test_panel_links_go_to_the_live_site():
    assert "https://matchmind.jericholabs.dev/matches" in HTML


def test_assets_exist_and_are_relative():
    assert "url(\"/static/" not in (ROOT / "landing.css").read_text(encoding="utf-8")
    assert 'src="/static/' not in HTML
    css = (ROOT / "landing.css").read_text(encoding="utf-8")
    # font files referenced relatively
    for name in (
        "space-grotesk-latin-600-normal.woff2",
        "inter-latin-400-normal.woff2",
        "inter-latin-500-normal.woff2",
        "jetbrains-mono-latin-500-normal.woff2",
    ):
        assert (ROOT / "fonts" / name).is_file()
        assert f"fonts/{name}" in css
    imgs = list((ROOT / "img").glob("*.webp"))
    assert len(imgs) >= 10
    for p in imgs:
        assert p.stat().st_size > 1000


def test_twenty_leagues_are_listed():
    assert HTML.count('class="chip"') == 20
    assert "Premier League, England" in HTML
    assert "UEFA Champions League, Europe" in HTML


def test_no_private_paths():
    blob = HTML + (ROOT / "landing.css").read_text() + (ROOT / "landing.js").read_text()
    for needle in ("/opt/matchmind", r"C:\\", "77.216", ".env", "BSD_API", "token"):
        assert needle.lower() not in blob.lower()
