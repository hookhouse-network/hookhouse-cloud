"""5 Dec: the native AAC encoder's perceptual noise substitution (PNS, on by default) pushed mastered Brain Snack mixes
from -1.6 to +0.4 / +0.9 dBTP, and the peak repair re-encoded with the same setting (a -4 dB ceiling still ended at
-0.1 dBTP), so the gate blocked the Short and its remake peaked again. Every mastered export now encodes AAC without
PNS (measured on 3 reels: the file stays within 0.1 dB of the mastered WAV at 256k)."""
import subprocess
from pathlib import Path

import numpy as np

from engine import quality
from engine.media import ffmpeg
from engine.snack import encode


def _pns_off(args) -> bool:
    args = [str(a) for a in args]
    return "aac" in args and "-aac_pns" in args and args[args.index("-aac_pns") + 1] == "0"


def test_the_shared_export_setting_turns_noise_substitution_off():
    assert _pns_off(ffmpeg.AAC) and _pns_off(ffmpeg.AAC_CLEAN)
    assert ffmpeg.AAC[ffmpeg.AAC.index("-b:a") + 1] == "256k"


def test_brain_snack_mux_uses_the_clean_encoder(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(encode, "_loudness", lambda wav: {})
    monkeypatch.setattr(encode.ffmpeg, "run", lambda args, cwd=None: seen.append(args))
    encode.mux(tmp_path / "v.mp4", np.zeros(4800, np.float32), tmp_path / "o.mp4", tmp_path)
    assert seen and _pns_off(seen[0])


def test_the_peak_repair_encodes_without_noise_substitution(monkeypatch, tmp_path):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"x")
    cmds = []

    def run(cmd, **kw):
        cmds.append(cmd)
        Path(cmd[-1]).write_bytes(b"y")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(quality.subprocess, "run", run)
    monkeypatch.setattr(encode, "_loudness", lambda p: {"input_i": "-15.7", "input_tp": "-1.3", "input_lra": "6",
                                                        "input_thresh": "-26", "target_offset": "0.1"})
    monkeypatch.setattr(quality, "_loudness_of", lambda p: (-14.0, -2.1))
    assert quality.fix_peaks(video, log=lambda *a: None)
    assert len(cmds) == 2 and _pns_off(cmds[1])            # extract the sound, then one clean re-master
