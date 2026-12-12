"""Pure conversion logic. No tkinter here."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    extension: str
    args: tuple
    audio_only: bool = False


def _p(key, label, ext, args, audio_only=False):
    return Preset(key, label, ext, tuple(args.split()), audio_only)


PRESETS = [
    _p("wmv", "WMV – Windows Media (best for EasyWorship)", ".wmv",
       "-c:v wmv2 -q:v 2 -c:a wmav2 -b:a 192k"),
    _p("mp4", "MP4 – H.264 (plays almost everywhere)", ".mp4",
       "-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart"),
    _p("avi", "AVI – MPEG-4 / MP3 (older players)", ".avi",
       "-c:v mpeg4 -q:v 3 -c:a libmp3lame -b:a 192k"),
    _p("mov", "MOV – H.264 (Apple / ProPresenter)", ".mov",
       "-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 192k"),
    _p("mpg", "MPG – MPEG-2 (DVD style)", ".mpg",
       "-c:v mpeg2video -q:v 3 -c:a mp2 -b:a 192k"),
    _p("webm", "WebM – VP9 (web)", ".webm",
       "-c:v libvpx-vp9 -crf 32 -b:v 0 -c:a libopus -b:a 128k"),
    _p("mp3", "MP3 – audio only", ".mp3", "-vn -c:a libmp3lame -b:a 192k", True),
    _p("wma", "WMA – audio only (Windows Media)", ".wma", "-vn -c:a wmav2 -b:a 192k", True),
]

SIZES = [
    ("Keep original size", None),
    ("1080p (Full HD)", 1080),
    ("720p (HD)", 720),
    ("480p (SD)", 480),
]

CANCELLED = -1000  # returned by run_conversion when the user cancels


def video_filter(max_height: Optional[int]) -> str:
    """One scale filter. Never upscales. Always gives even width and height."""
    if max_height:
        return f"scale=-2:'trunc(min({max_height},ih)/2)*2'"
    return "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def build_command(ffmpeg_path, input_path, output_path, preset: Preset, max_height=None) -> list:
    cmd = [str(ffmpeg_path), "-hide_banner", "-y", "-i", str(input_path), *preset.args]
    if not preset.audio_only:
        cmd += ["-vf", video_filter(max_height)]
    cmd += ["-progress", "pipe:1", "-nostats", str(output_path)]
    return cmd


def unique_output_path(input_path, extension, out_dir=None) -> Path:
    src = Path(input_path)
    folder = Path(out_dir) if out_dir else src.parent
    candidate = folder / f"{src.stem}{extension}"
    n = 0
    while candidate.exists() or candidate == src:
        n += 1
        candidate = folder / f"{src.stem} ({n}){extension}"
    return candidate


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_PROGRESS_RE = re.compile(r"^\s*out_time_(?:us|ms)=(\d+)\s*$")


def parse_duration(line: str) -> Optional[float]:
    m = _DURATION_RE.search(line)
    if not m:
        return None
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def parse_progress(line: str) -> Optional[float]:
    m = _PROGRESS_RE.match(line)
    if not m:
        return None
    return int(m.group(1)) / 1_000_000


def find_ffmpeg() -> Optional[str]:
    names = ["ffmpeg.exe", "ffmpeg"]
    folders = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        folders.append(Path(meipass))
    if getattr(sys, "frozen", False):
        folders.append(Path(sys.executable).parent)
    folders.append(Path(__file__).resolve().parent.parent / "ffmpeg")
    for folder in folders:
        for name in names:
            p = folder / name
            if p.is_file():
                return str(p)
    return shutil.which("ffmpeg")


def run_conversion(cmd, total_seconds_hint, on_progress, cancel_event, popen=subprocess.Popen):
    """Run ffmpeg. Return (returncode, last_log_lines). Returncode is CANCELLED on cancel."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    output = cmd[-1]
    tail = deque(maxlen=30)
    total = total_seconds_hint or None
    best = 0.0

    if cancel_event.is_set():
        return CANCELLED, []

    proc = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                 encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
                 stdin=subprocess.DEVNULL)

    def cancel():
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        try:
            os.remove(output)
        except OSError:
            pass
        return CANCELLED, list(tail)

    for line in proc.stdout:
        if cancel_event.is_set():
            return cancel()
        line = line.rstrip("\r\n")
        dur = parse_duration(line)
        if dur is not None:
            total = dur
            tail.append(line)
            continue
        secs = parse_progress(line)
        if secs is not None:
            if total:
                best = max(best, min(1.0, secs / total))  # never go backwards
                on_progress(best)
            continue
        if "=" in line and re.match(r"^\w+=\S*$", line):
            continue  # other -progress key=value lines
        if line.strip():
            tail.append(line)

    if cancel_event.is_set():
        return cancel()
    code = proc.wait()
    if code == 0:
        on_progress(1.0)
    return code, list(tail)
