"""5 Dec (Itihaas saga part 1): Kokoro has two Hindi men's voices; the narrator reads with one, so all four speaking
men shared the other and sounded the same. A person who finds every voice of their gender taken now gets a deeper or
lighter version of one ('<voice>@<factor>'): spoken faster/slower by Kokoro, then resampled to the same length."""
import numpy as np
import pytest

from engine import human_story
from engine.media import voice

SAGA = {"cast_voices": {"Chakradhwaj Singha": "older man", "Lachit Borphukan": "man",
                        "Atan Burhagohain": "older man", "Raja Ram Singh I": "man"},
        "beats": [{"speaker": n, "narration": "..."} for n in
                  ("Chakradhwaj Singha", "Lachit Borphukan", "Atan Burhagohain", "Raja Ram Singh I")]}


def test_four_hindi_men_get_four_different_voices_never_the_narrators():
    v = human_story.voices(SAGA, "hi", narrator="hm_omega")
    assert len(set(v.values())) == 4 and not any(x.split("@")[0] == "hm_omega" for x in v.values())
    assert v["Chakradhwaj Singha"] == "hm_psi"                     # the free voice first
    assert v["Lachit Borphukan"] == "hm_psi@0.9"                   # then a lighter version
    assert v["Atan Burhagohain"] == "hm_psi@1.15"                  # an older man: deeper first
    assert v["Raja Ram Singh I"] == "hm_psi@1.25"


def test_google_voices_are_shared_rather_than_varied():
    many = {"cast_voices": {f"W{i}": "woman" for i in range(3)},
            "beats": [{"speaker": f"W{i}", "narration": "..."} for i in range(3)]}
    g = human_story.voices(many, "hi", narrator="hi-IN-Chirp3-HD-Charon", engine="google")
    assert all("@" not in x for x in g.values())


def test_english_casts_keep_whole_voices_while_any_is_free():
    v = human_story.voices({"cast_voices": {"A": "man", "B": "man"},
                            "beats": [{"speaker": "A", "narration": "."}, {"speaker": "B", "narration": "."}]},
                           "en", narrator="bm_george")
    assert sorted(v.values()) == ["am_eric", "am_michael"]


@pytest.mark.parametrize("vid,want", [("hm_psi", ("hm_psi", 1.0)), ("hm_psi@1.15", ("hm_psi", 1.15)),
                                      ("hm_psi@x", ("hm_psi", 1.0)), ("hm_psi@3", ("hm_psi", 1.0))])
def test_variant_ids_are_read_safely(vid, want):
    assert voice.variant(vid) == want


class Pipe:
    """Kokoro stand-in: a 200 Hz tone whose length shrinks with speed (as Kokoro's pace does)."""
    def __init__(self):
        self.calls = []

    def __call__(self, text, voice, speed, split_pattern):
        self.calls.append((voice, speed))
        n = int(voice_sr() * 2.0 / speed)
        yield type("R", (), {"audio": np.sin(2 * np.pi * 200 * np.arange(n) / voice_sr()).astype(np.float32)})()


def voice_sr():
    return voice.SR


def _pitch(a, sr):
    spec = np.abs(np.fft.rfft(a))
    return np.argmax(spec) * sr / len(a)


def test_a_variant_keeps_the_length_and_moves_the_pitch(monkeypatch, tmp_path):
    import soundfile as sf
    pipe = Pipe()
    monkeypatch.setattr(voice, "_pipeline", lambda code: pipe)
    monkeypatch.setattr("engine.media.say.normalise", lambda t, lang, **k: t)
    plain = voice.synthesize("x", tmp_path / "a.wav", "hm_psi", "hi", speed=1.1)
    deep = voice.synthesize("x", tmp_path / "b.wav", "hm_psi@1.15", "hi", speed=1.1)
    assert pipe.calls == [("hm_psi", 1.1), ("hm_psi", pytest.approx(1.1 * 1.15))]   # Kokoro gets the plain voice id
    assert abs(deep - plain) < 0.02                                                   # same length
    a, sr = sf.read(tmp_path / "b.wav", dtype="float32")
    assert _pitch(a, sr) == pytest.approx(200 / 1.15, rel=0.02)                       # deeper by the factor
