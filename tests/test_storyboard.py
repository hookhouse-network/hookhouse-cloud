"""Storyboard (owner 15 Nov 2026: shots must SHOW what is said; light, fast, accurate). All network calls are fakes."""
import json
import time
from pathlib import Path

import pytest
from PIL import Image

from engine import storyboard as sb


class FakeBrain:
    def __init__(self, data):
        self.data, self.prompts = data, []

    def ask_json(self, task, prompt, **k):
        self.prompts.append(prompt)
        return self.data, None


CH = {"id": "unsolved_after_dark", "name": "Creepy Case Club", "language": "en",
      "style": {"ai_style": "moody cinematic film still"}}


def _script(n=3):
    return {"title": "Lake", "beats": [{"narration": f"line {k}", "visual": "photo"} for k in range(n)]}


def test_plan_fills_every_beat_and_builds_prompts():
    data = {"bible": {"era": "Louisiana 1980", "cast": {"RIG": "tall steel derrick"}},
            "shots": [{"i": 1, "type": "scene", "see": "aerial lake with rig", "cast": ["RIG"], "action": "push_in"},
                      {"i": 2, "type": "number", "see": "close drill bit", "action": "spin"},
                      {"i": 3, "type": "real", "see": "the real island", "cast": []}]}
    s = _script()
    s["beats"][1]["big_text"] = "14 INCHES"
    assert sb.plan(FakeBrain(data), s, CH, log=lambda *a: None)
    b0, b1, b2 = s["beats"]
    assert b0["visual"] == "scene" and b0["action"] == "push_in"
    assert "tall steel derrick" in b0["_prompt"] and "Louisiana 1980" in b0["_prompt"] and "no text" in b0["_prompt"]
    assert b1["visual"] == "text" and b1["action"] == ""          # unknown action dropped
    assert b2["visual"] == "photo" and b2["_era"] == "Louisiana 1980"


def test_plan_failure_keeps_old_behaviour():
    s = _script()
    assert not sb.plan(FakeBrain(None), s, CH, log=lambda *a: None)
    assert all("see" not in b for b in s["beats"])


def test_sports_and_myth_rules_reach_the_writer():
    br = FakeBrain({"shots": []})
    sb.plan(br, _script(), dict(CH, id="cricket_ke_kisse"), log=lambda *a: None)
    assert "never be recognisable" in br.prompts[0]
    br = FakeBrain({"shots": []})
    sb.plan(br, _script(), dict(CH, id="itihaas_ke_raaz"), log=lambda *a: None)
    assert "Mughal" in br.prompts[0]


def test_human_story_speakers_are_on_screen_in_their_fixed_look():
    # P3s step 3, 30 Nov: the plan saw only narration, never who speaks; the hero's look and speakers now reach it
    data = {"bible": {"era": "Jhansi 1858", "cast": {"Jhalkari Bai": "young Koli woman, a scar on her left brow"}},
            "shots": [{"i": 1, "type": "scene", "see": "fort walls at dawn", "cast": []},
                      {"i": 2, "type": "scene", "see": "she faces the general", "cast": []},
                      {"i": 3, "type": "scene", "see": "a British officer", "cast": []}]}
    s = {"title": "Jhalkari", "beats": [{"narration": "The fort is surrounded."},
                                        {"narration": "I am the queen!", "speaker": "Jhalkari Bai"},
                                        {"narration": "Are you the queen?", "speaker": "General Rose"}]}
    br = FakeBrain(data)
    hs = dict(CH, id="itihaas_ke_raaz", style={"ai_style": "epic anime", "telling": "human_story"})
    assert sb.plan(br, s, hs, log=lambda *a: None)
    assert "HERO" in br.prompts[0] and "2. [Jhalkari Bai] I am the queen!" in br.prompts[0]
    assert "1. The fort is surrounded." in br.prompts[0]                 # narrator lines stay unmarked
    b0, b1, b2 = s["beats"]
    assert b1["cast"] == ["Jhalkari Bai"] and "scar on her left brow" in b1["_prompt"]
    assert b2["cast"] == [] and b0["cast"] == []                       # no cast entry for him: nothing invented
    br2 = FakeBrain({"shots": []})
    sb.plan(br2, _script(), dict(CH, id="itihaas_ke_raaz"), log=lambda *a: None)
    assert "HERO" not in br2.prompts[0]                                 # only opted-in channels


def test_quota_block_skips_source_until_tomorrow(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setattr(sb, "QUOTA_PC", tmp_path / "q_pc.json")
    monkeypatch.setenv("HOOKHOUSE_RUNNER", "1")
    assert sb._open("cloudflare")
    sb._block("cloudflare")
    assert not sb._open("cloudflare")
    assert json.loads((tmp_path / "q.json").read_text())["cloudflare"] > time.time()
    monkeypatch.delenv("HOOKHOUSE_RUNNER")               # on the PC: its own file (the pull replaces data/state)
    sb._block("hf")
    assert json.loads((tmp_path / "q_pc.json").read_text())["hf"] > time.time() and not sb._open("hf")


def test_scene_redraws_until_eyes_pass(tmp_path, monkeypatch):
    pics = []

    def fake_draw(prompt, seed, size, variant=0):
        p = tmp_path / f"p{variant}.jpg"
        Image.new("RGB", (64, 112)).save(p)
        pics.append(variant)
        return p, "cloudflare"
    verdicts = iter([{"score": 4, "text": True, "wrong": "", "ok": False},
                     {"score": 9, "text": False, "wrong": "", "ok": True}])
    monkeypatch.setattr(sb, "draw", fake_draw)
    monkeypatch.setattr(sb, "eyes", lambda *a, **k: next(verdicts))
    v = sb.scene({"_prompt": "x", "narration": "n", "see": "s"}, "", (1080, 1920), log=lambda *a: None)
    assert pics == [0, 1] and v["path"].name == "p1.jpg" and v["match"] == 0.9 and v["frame"] == "full"
    assert v["credit"] == "AI-generated image"                   # AI label path stays on


def test_an_animal_is_drawn_after_its_real_picture_and_never_shown_as_another(tmp_path, monkeypatch):
    from engine import story
    from engine.media import local_sd, visuals
    dead, eel = (visuals.Visual(tmp_path / f"{n}.png", "wikimedia", f"{n}.png by Ryder", meta={"url": f"https://c/{n}.png?utm=x.org", "text": n})
                 for n in ("dead", "eel"))
    for v in (dead, eel):
        Image.new("RGB", (1200, 700), "black").save(v.path)
    page = {"templates": [{"title": "Template:Speciesbox"}]}
    monkeypatch.setattr(visuals, "commons", lambda *a, **k: {"query": {"pages": {"1": page}}})
    monkeypatch.setattr(visuals, "wikimedia", lambda q, article="", **k: [dead] if article else [eel])
    monkeypatch.setattr(visuals, "_download", lambda url, dest: eel.path if "eel" in url and dest.suffix == ".png" else pytest.fail(url))
    monkeypatch.setattr(visuals, "CACHE", tmp_path)
    monkeypatch.setattr(sb, "compare", lambda paths, said, see: [3, 9] if paths == [dead.path, eel.path] and "are black" in said
                        and see.endswith("1: dead; 2: eel") else pytest.fail(see))
    monkeypatch.setattr(story, "wikipedia_summaries", lambda t, **k: "Pelican eels are black.")
    monkeypatch.setattr(sb, "CACHE", tmp_path / "scenes")
    monkeypatch.setattr(local_sd, "DROPPED", [])
    br = FakeBrain({"bible": {"era": "deep sea", "cast": {"EEL": "black eel"}},
                    "shots": [{"i": k, "type": "scene", "see": f"the eel {k}", "cast": ["EEL"]} for k in (1, 2, 3)]})
    s = dict(_script(), grounded=["Pelican eel"])
    assert sb.plan(br, s, dict(CH, style={"ai_style": "photoreal", "only_subject": True}), log=lambda *a: None)
    b = s["beats"][1]
    assert "Pelican eels are black." in br.prompts[0] and b["_prompt"].startswith(sb.AFTER_REAL)
    assert b["_ref"] == ["https://c/eel.png?utm=x.org", "eel.png by Ryder"]
    refs, answers = [], iter(['{"score": 9, "same_animal": false}', '{"score": 9, "same_animal": true}', '{"score": 9, "same_animal": false}'])
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(sb, "_eyes_answer", lambda im, q: refs.append((im.size, q[:4])) or next(answers))
    monkeypatch.setattr(sb, "_cloudflare", lambda p, seed, size, ref="": refs.append(ref) or eel.path.read_bytes())
    got = sb.scene(b, "", (1080, 1920), log=lambda *a: None)
    assert got["match"] == 0.9 and got["credit"] == "AI-generated image, drawn after eel.png by Ryder"
    assert Image.open(refs[0]).size[0] < 512 and refs[1][1] == "LEFT" and refs[1][0][0] > 1000 and len(refs) == 4
    assert sb.reuse(b, [{"see": b["see"] + " swims", "path": str(eel.path), "source": "ai_scene_cloudflare"}], log=lambda *a: None) is None
    monkeypatch.setattr(sb, "_cloudflare", lambda *a: None)
    monkeypatch.setattr(sb, "_local", lambda *a: pytest.fail("the PC cannot draw after a picture"))
    assert sb.scene(dict(b, _prompt="new"), "", (1080, 1920), log=lambda *a: None) is None and local_sd.DROPPED
    for scores in (None, [3, 4]):
        monkeypatch.setattr(sb, "compare", lambda *a, s=scores: s)
        assert sb.reference("Pelican eel", "") is None
    page.pop("templates")
    assert visuals.animal_pictures("Great Barrier Reef") == []


def test_scene_none_when_no_free_picture_left(monkeypatch):
    monkeypatch.setattr(sb, "draw", lambda *a, **k: None)
    assert sb.scene({"_prompt": "x"}, "", (1080, 1920)) is None


def test_eyes_without_key_never_blocks(tmp_path):
    p = tmp_path / "a.jpg"
    Image.new("RGB", (32, 32)).save(p)
    assert sb.eyes(p, "n", "s")["ok"]


def test_cloudflare_daily_limit_blocks(monkeypatch, tmp_path):
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")

    class R:
        status_code = 429
        headers = {"content-type": "application/json"}

        def json(self):
            return {"errors": [{"code": 4006, "message": "daily free allocation"}], "success": False}
    sent = []
    monkeypatch.setattr(sb.requests, "post", lambda url, **k: sent.append(k["json"]) or R())
    assert sb._cloudflare("p", 1) is None and not sb._open("cloudflare")
    assert set(sent[0]) == {"prompt", "steps"}                   # FLUX schema has no seed (additionalProperties false)
    assert len(sent) == len(sb.CF_MODELS)                        # every backup model tried once, then the day is over
    assert sb._cloudflare("p", 1) is None and len(sent) == len(sb.CF_MODELS)   # no wasted calls after the block


def test_cloudflare_minute_limit_waits_not_blocks(monkeypatch, tmp_path):
    """17 Nov: a per-minute 429 blocked all pictures for a whole day; now it waits and the next try draws."""
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setattr(sb.time, "sleep", lambda s: None)
    import base64
    replies = [(429, {"errors": [{"code": 3040, "message": "Capacity temporarily exceeded"}]}),
               (200, {"result": {"image": base64.b64encode(b"jpg").decode()}})]

    class R:
        def __init__(self, code, data):
            self.status_code, self._d = code, data
            self.headers = {"content-type": "application/json"}

        def json(self):
            return self._d
    monkeypatch.setattr(sb.requests, "post", lambda url, **k: R(*replies.pop(0)))
    assert sb._cloudflare("p", 1) == b"jpg" and sb._open("cloudflare") and sb._open("cf_flux")


def test_images_blocked_only_when_both_sources_are_out(monkeypatch, tmp_path):
    """Owner 15 Nov: when the free pictures run out the video waits; it is never made of word cards."""
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setenv("HF_TOKEN", "h")
    assert not sb.images_blocked()
    sb._block("cloudflare")
    assert not sb.images_blocked()                    # HF still draws
    sb._block("hf")
    assert sb.images_blocked() and sb.reset_at() > time.time()


def test_hf_client_gets_the_token_under_its_real_name(monkeypatch, tmp_path):
    """gradio_client 1.x takes hf_token=; token= raised TypeError so the HF fallback never ran."""
    import sys
    import types
    seen = {}

    class FakeClient:
        def __init__(self, space, **k):
            seen.update(k)

        def predict(self, **k):
            p = tmp_path / "x.webp"
            p.write_bytes(b"img")
            return (str(p), 1)
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setenv("HF_TOKEN", "h")
    monkeypatch.setitem(sys.modules, "gradio_client", types.SimpleNamespace(Client=FakeClient))
    assert sb._hf("p", 1, (1080, 1920)) == b"img" and seen.get("hf_token") == "h"


def test_memory_bundle_never_carries_videos(tmp_path, monkeypatch):
    from engine.cloud import state
    from cryptography.fernet import Fernet
    monkeypatch.setenv("STATE_KEY", Fernet.generate_key().decode())
    (tmp_path / "data/telegram/previews").mkdir(parents=True)
    (tmp_path / "data/telegram/previews/x.mp4").write_bytes(b"0" * 1000)
    (tmp_path / "data/telegram/state.json").write_text("{}")
    out = tmp_path / "out"
    assert state.unpack(state.pack(tmp_path), out) == 1
    assert not (out / "data/telegram/previews/x.mp4").exists()


def test_pollinations_draws_and_blocks_when_pollen_is_gone(monkeypatch, tmp_path):
    """17 Nov: third free picture source (Z-Image Turbo, Apache 2.0) once Cloudflare's daily neurons are used."""
    monkeypatch.setattr(sb, "QUOTA", tmp_path / "q.json")
    monkeypatch.setenv("POLLINATIONS_KEY", "sk_test")
    replies = [(200, "image/jpeg", b"img"), (402, "application/json", b"{}")]
    seen = []

    class R:
        def __init__(self, code, ct, body):
            self.status_code, self.headers, self.content = code, {"content-type": ct}, body
            self.ok = code < 400
    monkeypatch.setattr(sb.requests, "get", lambda url, **k: seen.append(k["params"]) or R(*replies.pop(0)))
    assert sb._pollinations("p", 1, (1080, 1920)) == b"img"
    assert seen[0]["model"] == "zimage" and (seen[0]["width"], seen[0]["height"]) == (1080, 1920)
    assert sb._pollinations("p", 1, (1080, 1920)) is None and not sb._open("pollinations")
    sb._block("cloudflare")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert sb.images_blocked()


def test_a_short_batch_is_asked_again_and_a_failed_one_never_stops_the_others():
    # 30 Nov: a Deep Blue long got 64 of 123 shots planned; one failed batch used to abort every batch after it
    s = _script(6)
    answers = [RuntimeError("busy"), RuntimeError("busy"),                                  # beats 1-3: fail twice
               {"shots": [{"i": 4, "type": "scene", "see": "a diver"}]},                    # beats 4-6: 1 of 3 ...
               {"shots": [{"i": k, "type": "scene", "see": f"shot {k}"} for k in (4, 5, 6)]}]   # ... asked again

    class B:
        calls = 0

        def ask_json(self, task, prompt, **k):
            B.calls += 1
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a, None
    logs = []
    ok = sb.plan(B(), s, CH, log=logs.append, chunk=3)
    assert B.calls == 4 and [b.get("see") for b in s["beats"]][3:] == ["shot 4", "shot 5", "shot 6"]
    assert all("see" not in b for b in s["beats"][:3]) and not ok                # 3 of 6 planned: under 70 %
    assert any("asking again" in m for m in logs)


CLIPS = {"bible": {}, "shots": [{"i": 1, "type": "clip", "see": "the captain at the wheel", "query": "captain wheel"},
                                {"i": 2, "type": "clip", "see": "storm waves hit a ship", "query": "storm waves ship"},
                                {"i": 3, "type": "clip", "see": "a dark wave rises"}]}


def test_a_dark_drawing_with_a_lit_subject_is_not_plain(tmp_path):
    import cv2
    import numpy as np
    from engine import story
    im = np.full((1920, 1080, 3), 8, np.uint8)
    cv2.imwrite(str(tmp_path / "black.jpg"), im)
    for y in range(480, 1200, 60):
        for x in range(200 + (y // 60 % 2) * 60, 880, 120):
            im[y:y + 60, x:x + 60] = (120, 230, 200)
    cv2.imwrite(str(tmp_path / "fish.jpg"), im)
    assert story._too_plain(tmp_path / "fish.jpg", strict=True) and story._too_plain(tmp_path / "black.jpg", drawn=True)
    assert not story._too_plain(tmp_path / "fish.jpg", strict=True, drawn=True)


def test_a_clip_shot_searches_for_moving_footage():
    s = _script()
    assert sb.plan(FakeBrain(CLIPS), s, CH, log=lambda *a: None)
    b0, b1, b2 = s["beats"]
    assert b1["visual"] == "footage" and b1["query"] == "storm waves ship"
    assert b0["visual"] == "scene" and b0["see"] == "the captain at the wheel" and b2["visual"] == "scene"


@pytest.mark.parametrize("ch", [dict(CH, id="clutch_tales"), dict(CH, style={"visual_era": "ancient"})])
def test_sports_and_mythology_never_take_stock_clips(ch):
    s = _script()
    sb.plan(FakeBrain(CLIPS), s, ch, log=lambda *a: None)
    assert all(b["visual"] != "footage" for b in s["beats"])


def test_footage_beats_try_several_clips_before_a_still(monkeypatch, tmp_path):
    from engine import story
    from engine.media import footage
    clips = [footage.Footage(f"u{k}", "pixabay", "storm waves", "c", "l", "storm waves ship") for k in range(3)]
    monkeypatch.setattr(story, "_SEARCH_CACHE", {})
    monkeypatch.setattr(footage, "search", lambda q, o: clips)
    monkeypatch.setattr(story, "_match", lambda items, texts, scene: (0, 0.9))
    monkeypatch.setattr(footage, "fetch_segment", lambda f, s: tmp_path / f"{f.url}.mp4")
    monkeypatch.setattr(sb, "photo_verdict", lambda got, *a, **k: {
        "ok": got["path"].name == "u2.mp4", "score": 9 if got["path"].name == "u2.mp4" else 1})
    beat = {"visual": "footage", "query": "storm waves ship", "narration": "The storm hit.", "see": "waves", "_prompt": "p"}
    got = story.find_beat_visual(beat, 2.0, [], tmp_path, 1, "en", "", set(), (1080, 1920), log=lambda *a: None,
                                 channel=CH)
    assert got["kind"] == "video" and got["path"].name == "u2.mp4"


def test_ai_made_stock_is_never_offered_as_real(monkeypatch):
    from types import SimpleNamespace
    from engine.media import footage, visuals
    monkeypatch.setenv("PIXABAY_API_KEY", "k")
    v = {"large": {"url": "https://x/a.mp4"}}
    img = {"largeImageURL": "https://x/a.jpg", "tags": "reef"}
    hits = {"videos": [{"id": 1, "videos": v, "tags": "reef", "isAiGenerated": True},
                       {"id": 2, "videos": v, "tags": "reef", "isLowQuality": True}, {"id": 3, "videos": v, "tags": "reef"}],
            "": [dict(img, id=1, isAiGenerated=True), dict(img, id=2)]}
    ses = SimpleNamespace(get=lambda url, **k: SimpleNamespace(
        json=lambda: {"hits": hits["videos" if "videos" in url else ""]}))
    monkeypatch.setattr(footage, "session", lambda: ses)
    monkeypatch.setattr(visuals, "session", lambda: ses)
    assert len(footage.pixabay_video("reef")) == 1 and len(visuals.pixabay("reef", download=False)) == 1


def test_a_busy_library_is_asked_again_and_an_empty_answer_expires(monkeypatch):
    from types import SimpleNamespace
    from engine import story
    from engine.media import visuals
    answers = [{"error": {"code": "cirrussearch-too-busy-error"}}, {"query": {"pages": {}}}]
    monkeypatch.setattr(visuals, "_get", lambda *a, **k: SimpleNamespace(json=lambda: answers.pop(0)))
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert "query" in visuals.commons({})
    answers[:] = [{"error": {"code": "cirrussearch-too-busy-error"}}, {"query": {"search": [{"title": "Emperor Norton"}]}}]
    assert story._wiki_hits("Emperor Norton") == ["Emperor Norton"] and not answers
    answers[:] = [{"error": {"code": "cirrussearch-too-busy-error"}}] * 2 + [{"query": {"pages": {"5": {"title": "Argonaut (animal)"}}}}]
    assert story._wiki_hits("Argonaut (animal)") == ["Argonaut (animal)"] and not answers
    monkeypatch.setattr(story, "_SEARCH_CACHE", {})
    calls = []
    find = lambda: calls.append(1) or ([] if len(calls) == 1 else ["clip"])
    assert story._cached("k", "q", find) == [] and story._cached("k", "q", find) == [] and len(calls) == 1
    monkeypatch.setattr(story, "EMPTY_SEARCH_S", -1)
    assert story._cached("k", "q", find) == ["clip"]


def test_a_clip_is_checked_by_its_preview_and_only_the_fitting_one_is_downloaded(monkeypatch, tmp_path):
    from engine import story
    from engine.media import footage
    clips = [footage.Footage(f"u{k}", "pixabay", "storm waves", "c", "l", "storm waves ship") for k in range(3)]
    monkeypatch.setattr(story, "_SEARCH_CACHE", {})
    monkeypatch.setattr(footage, "search", lambda q, o: clips)
    monkeypatch.setattr(story, "_match", lambda items, texts, scene: (0, 0.9))
    monkeypatch.setattr(footage, "preview", lambda f: tmp_path / f"{f.url}.jpg")
    monkeypatch.setattr(sb, "eyes", lambda p, *a, **k: {"ok": p.name == "u1.jpg", "score": 9 if p.name == "u1.jpg" else 1})
    fetched = []
    monkeypatch.setattr(footage, "fetch_segment", lambda f, s: fetched.append(f.url) or tmp_path / "x.mp4")
    beat = {"visual": "footage", "query": "storm waves ship", "narration": "The storm hit.", "see": "waves", "_prompt": "p"}
    got = story.find_beat_visual(beat, 2.0, [], tmp_path, 1, "en", "", set(), (1080, 1920), log=lambda *a: None,
                                 channel=CH)
    assert got["kind"] == "video" and fetched == ["u1"]


def test_the_smallest_full_hd_file_is_downloaded(monkeypatch):
    from types import SimpleNamespace
    from engine.media import footage
    monkeypatch.setenv("PIXABAY_API_KEY", "k")
    v = {"large": {"url": "4k", "width": 3840, "height": 2160}, "small": {"url": "hd", "width": 1920, "height": 1080},
         "tiny": {"url": "sd", "width": 1280, "height": 720}}
    monkeypatch.setattr(footage, "session", lambda: SimpleNamespace(get=lambda *a, **k: SimpleNamespace(
        json=lambda: {"hits": [{"id": 1, "videos": v}, {"id": 2, "videos": {"tiny": v["tiny"]}}]})))
    assert [f.url for f in footage.pixabay_video("sea")] == ["hd", "sd"]


def test_a_long_opening_line_gets_a_second_picture():
    line = "The crew fought the storm for eleven hours before the radio went quiet."
    script = {"title": "Storm", "beats": [{"narration": line}, {"narration": line}]}
    brain = FakeBrain({"bible": {}, "shots": [{"i": 1, "type": "scene", "see": "A ship in huge waves.", "see2": "A wet hand on a radio dial."},
                       {"i": 2, "type": "scene", "see": "A dark cabin.", "see2": "A boot."}]})
    sb.plan(brain, script, CH, "short", log=lambda *a: None)
    first, later = script["beats"]
    assert first["_prompt2"].startswith("A wet hand on a radio dial.") and "see2" not in later
    short = {"title": "Storm", "beats": [{"narration": "The radio went quiet."}]}
    sb.plan(FakeBrain({"bible": {}, "shots": [{"i": 1, "type": "scene", "see": "A radio.", "see2": "A hand."}]}), short, CH, "short",
            log=lambda *a: None)
    assert "see2" not in short["beats"][0]
