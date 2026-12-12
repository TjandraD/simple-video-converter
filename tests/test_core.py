import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from converter import core
from converter.core import PRESETS, SIZES, Preset

BY_KEY = {p.key: p for p in PRESETS}


def test_presets_order_and_audio_flags():
    assert [p.key for p in PRESETS] == ["wmv", "mp4", "avi", "mov", "mpg", "webm", "mp3", "wma"]
    assert [p.key for p in PRESETS if p.audio_only] == ["mp3", "wma"]
    assert BY_KEY["wmv"].args[:4] == ("-c:v", "wmv2", "-q:v", "2")
    assert BY_KEY["wmv"].extension == ".wmv"


def test_sizes():
    assert SIZES[0] == ("Keep original size", None)
    assert [s[1] for s in SIZES] == [None, 1080, 720, 480]


def test_build_command_no_resize_has_even_scale():
    cmd = core.build_command("ff", "in.mp4", "out.wmv", BY_KEY["wmv"], None)
    assert cmd[:5] == ["ff", "-hide_banner", "-y", "-i", "in.mp4"]
    i = cmd.index("-vf")
    assert cmd[i + 1] == "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    assert cmd.count("-vf") == 1
    assert cmd[-4:] == ["-progress", "pipe:1", "-nostats", "out.wmv"]
    assert "wmv2" in cmd


def test_build_command_resize_single_filter_never_upscales():
    cmd = core.build_command("ff", "in.mp4", "out.mp4", BY_KEY["mp4"], 1080)
    assert cmd.count("-vf") == 1
    assert cmd[cmd.index("-vf") + 1] == "scale=-2:'trunc(min(1080,ih)/2)*2'"


def test_build_command_audio_only_has_no_filter():
    for key in ("mp3", "wma"):
        cmd = core.build_command("ff", "in.mp4", "out.x", BY_KEY[key], 720)
        assert "-vf" not in cmd
        assert "-vn" in cmd


@pytest.mark.parametrize("preset", [p for p in PRESETS if not p.audio_only], ids=lambda p: p.key)
def test_build_command_every_video_preset_has_filter(preset):
    for h in (None, 480):
        cmd = core.build_command("ff", "i", "o", preset, h)
        assert cmd.count("-vf") == 1


def test_unique_output_path_basic(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_text("x")
    assert core.unique_output_path(src, ".wmv") == tmp_path / "a.wmv"


def test_unique_output_path_existing_and_same_as_input(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_text("x")
    assert core.unique_output_path(src, ".mp4") == tmp_path / "a (1).mp4"
    (tmp_path / "a (1).mp4").write_text("x")
    assert core.unique_output_path(src, ".mp4") == tmp_path / "a (2).mp4"


def test_unique_output_path_out_dir(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_text("x")
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.mp4").write_text("x")
    assert core.unique_output_path(src, ".mp4", out) == out / "a (1).mp4"


def test_parse_duration():
    assert core.parse_duration("  Duration: 00:01:23.45, start: 0.0, bitrate: 1 kb/s") == pytest.approx(83.45)
    assert core.parse_duration("  Duration: 01:00:00.00, x") == 3600
    assert core.parse_duration("  Duration: N/A, bitrate: N/A") is None
    assert core.parse_duration("nothing") is None


def test_parse_progress():
    assert core.parse_progress("out_time_us=1500000") == 1.5
    assert core.parse_progress("out_time_ms=2000000") == 2.0
    assert core.parse_progress("out_time_us=N/A") is None
    assert core.parse_progress("frame=3") is None


def test_find_ffmpeg_prefers_meipass(tmp_path, monkeypatch):
    exe = tmp_path / "ffmpeg"
    exe.write_text("x")
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    assert core.find_ffmpeg() == str(exe)


def test_find_ffmpeg_falls_back_to_path(monkeypatch):
    monkeypatch.setattr(core.shutil, "which", lambda n: "/x/ffmpeg")
    monkeypatch.setattr(core.Path, "is_file", lambda self: False)
    assert core.find_ffmpeg() == "/x/ffmpeg"


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = iter(lines)
        self.code = code
        self.terminated = False

    def wait(self, timeout=None):
        return self.code

    def terminate(self):
        self.terminated = True

    def kill(self):
        pass


def test_run_conversion_fake_success_and_progress():
    lines = ["  Duration: 00:00:10.00, start\n", "out_time_us=2500000\n", "frame=1\n",
             "out_time_ms=10000000\n", "progress=end\n"]
    seen = []
    code, log = core.run_conversion(["ff", "o"], None, seen.append, threading.Event(),
                                    popen=lambda *a, **k: FakeProc(lines))
    assert code == 0
    assert seen[0] == 0.25 and seen[1] == 1.0 and seen[-1] == 1.0
    assert log == ["Duration: 00:00:10.00, start".strip()] or len(log) == 1


def test_run_conversion_fake_failure_keeps_log():
    lines = ["Some error\n", "Another\n"]
    code, log = core.run_conversion(["ff", "o"], 5, lambda f: None, threading.Event(),
                                    popen=lambda *a, **k: FakeProc(lines, code=1))
    assert code == 1
    assert log == ["Some error", "Another"]


def test_run_conversion_fake_cancel_removes_output(tmp_path):
    out = tmp_path / "partial.wmv"
    out.write_text("x")
    ev = threading.Event()
    proc = FakeProc(["a\n", "b\n"])
    ev.set()
    # cancel set after process start: simulate by setting during iteration
    ev.clear()

    def gen():
        yield "a\n"
        ev.set()
        yield "b\n"

    proc.stdout = gen()
    code, _ = core.run_conversion(["ff", str(out)], None, lambda f: None, ev, popen=lambda *a, **k: proc)
    assert code == core.CANCELLED
    assert proc.terminated
    assert not out.exists()


def test_run_conversion_cancelled_before_start():
    ev = threading.Event()
    ev.set()
    code, _ = core.run_conversion(["ff", "o"], None, lambda f: None, ev,
                                  popen=lambda *a, **k: pytest.fail("must not start"))
    assert code == core.CANCELLED


FFMPEG = shutil.which("ffmpeg")


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
def test_real_conversion_odd_size(tmp_path):
    src = tmp_path / "in.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=641x361:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264",
                    "-c:a", "aac", str(src)], check=True)
    out = tmp_path / "out.avi"
    seen = []
    cmd = core.build_command(FFMPEG, src, out, BY_KEY["avi"], None)
    code, log = core.run_conversion(cmd, None, seen.append, threading.Event())
    assert code == 0, log
    assert out.exists() and out.stat().st_size > 0
    assert seen and seen[-1] == 1.0
