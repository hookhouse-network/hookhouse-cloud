"""29 Nov: items fixed but unable to re-test themselves are closed by every cloud run from config/heal_resolve.yaml."""
from engine import heal


def test_listed_items_close(monkeypatch, tmp_path):
    monkeypatch.setattr(heal, "QUEUE", tmp_path / "q.json")
    heal.report("preflight:Instagram stream_clips", "Unsupported get request", channel="stream_clips",
                platform="instagram")
    cfg = tmp_path / "r.yaml"
    cfg.write_text('resolve:\n  - signature: "preflight:Instagram stream_clips"\n    why: test\n', encoding="utf-8")
    assert heal.resolve_listed(cfg, log=lambda *a: None) == 1
    assert heal.resolve_listed(cfg, log=lambda *a: None) == 0                    # idempotent
    assert not [s for s, _it in heal.open_items("high")]


def test_a_broken_or_missing_file_closes_nothing(tmp_path):
    assert heal.resolve_listed(tmp_path / "missing.yaml", log=lambda *a: None) == 0
    bad = tmp_path / "bad.yaml"
    bad.write_text("resolve: [unclosed", encoding="utf-8")
    assert heal.resolve_listed(bad, log=lambda *a: None) == 0


def test_the_shipped_list_parses():
    import yaml
    rows = yaml.safe_load(heal.RESOLVE_FILE.read_text(encoding="utf-8"))["resolve"]
    assert all(r.get("signature") and r.get("why") for r in rows)
