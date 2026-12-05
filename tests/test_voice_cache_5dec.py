"""5 Dec: saga part 1 stopped for pictures after 13 minutes of voice and 21 of caption timing, and its retry would do
both again. A line read once (same text, voice, speed, pause) and the word timings of the same audio are reused."""
import numpy as np
import soundfile as sf

from engine.media import transcribe as tr
from engine.media import voice


class Pipe:
    def __init__(self):
        self.calls = 0

    def __call__(self, text, voice, speed, split_pattern):
        self.calls += 1
        n = int(voice_sr() * 1.5 / speed)
        yield type("R", (), {"audio": (0.3 * np.sin(np.arange(n) / 7.0)).astype(np.float32)})()


def voice_sr():
    return voice.SR


def test_a_line_read_once_is_reused_and_a_new_speed_reads_again(monkeypatch, tmp_path):
    pipe = Pipe()
    monkeypatch.setattr(voice, "_pipeline", lambda code: pipe)
    monkeypatch.setattr("engine.media.say.normalise", lambda t, lang, **k: t)
    a = voice.synthesize("line one", tmp_path / "a.wav", "hm_psi", "hi", speed=1.1, pause_s=0.1, trim=True)
    b = voice.synthesize("line one", tmp_path / "b.wav", "hm_psi", "hi", speed=1.1, pause_s=0.1, trim=True)
    assert pipe.calls == 1 and abs(a - b) < 1e-6
    assert (tmp_path / "a.wav").read_bytes() == (tmp_path / "b.wav").read_bytes()
    voice.synthesize("line one", tmp_path / "c.wav", "hm_psi", "hi", speed=1.2, pause_s=0.1, trim=True)
    voice.synthesize("line one", tmp_path / "d.wav", "hm_psi@1.15", "hi", speed=1.1, pause_s=0.1, trim=True)
    assert pipe.calls == 3                                  # another speed or voice is read afresh
    assert not list(voice.CACHE.glob("*.part"))


def test_a_damaged_cache_file_is_read_again(monkeypatch, tmp_path):
    pipe = Pipe()
    monkeypatch.setattr(voice, "_pipeline", lambda code: pipe)
    monkeypatch.setattr("engine.media.say.normalise", lambda t, lang, **k: t)
    voice.synthesize("x", tmp_path / "a.wav", "af_sarah", "en", speed=1.0)
    for f in voice.CACHE.glob("*.wav"):
        f.write_bytes(b"not a wav")
    d = voice.synthesize("x", tmp_path / "b.wav", "af_sarah", "en", speed=1.0)
    assert pipe.calls == 2 and d > 1.0


def test_word_timings_of_the_same_audio_are_reused(monkeypatch, tmp_path):
    calls = []

    class Model:
        def transcribe(self, audio, **kw):
            calls.append(1)
            w = type("W", (), {"word": " hello", "start": 0.1, "end": 0.5})()
            return [type("S", (), {"words": [w]})()], None
    monkeypatch.setattr(tr, "_model", lambda size: Model())
    monkeypatch.setattr(tr, "load_16k", lambda p: np.zeros(16000, dtype=np.float32))
    wav = tmp_path / "n.wav"
    sf.write(wav, np.zeros(2400, dtype=np.float32), 24000)
    first = tr.transcribe(wav, language="hi")
    again = tr.transcribe(wav, language="hi")
    assert len(calls) == 1 and [(w.text, w.start, w.end) for w in again] == [("hello", 0.1, 0.5)] == \
        [(w.text, w.start, w.end) for w in first]
    tr.transcribe(wav, language="en")                       # another language listens again
    sf.write(wav, np.ones(2400, dtype=np.float32) * 0.1, 24000)
    tr.transcribe(wav, language="hi")                       # other audio too
    assert len(calls) == 3


def test_the_disk_cleanup_ages_both_caches():
    from engine import cleanup
    assert ("cache/voice", 3) in cleanup.CACHES and ("cache/heard", 7) in cleanup.CACHES
