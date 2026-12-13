"""
Video preview and metadata probing engine powered by bundled FFmpeg.
"""
import os
import re
import sys
import threading
import subprocess
from typing import Callable, Dict, Optional


def _win_no_window():
    if sys.platform != "win32":
        return None, 0
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return si, subprocess.CREATE_NO_WINDOW


def probe_video(video_path: str, ffmpeg_path: str, timeout: int = 10) -> Dict[str, float]:
    """
    Probe video duration (seconds), width, height, and fps using ffmpeg -i stderr output.
    """
    result = {"duration": 0.0, "width": 0, "height": 0, "fps": 25.0}
    if not ffmpeg_path or not os.path.isfile(ffmpeg_path) or not os.path.isfile(video_path):
        return result

    si, flags = _win_no_window()
    try:
        proc = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-i", video_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=si,
            creationflags=flags,
            timeout=timeout,
        )
        info = proc.stderr or ""

        dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", info)
        if dur_match:
            hrs = int(dur_match.group(1))
            mins = int(dur_match.group(2))
            secs = float(dur_match.group(3))
            result["duration"] = hrs * 3600.0 + mins * 60.0 + secs

        vid_match = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", info)
        if vid_match:
            result["width"] = int(vid_match.group(1))
            result["height"] = int(vid_match.group(2))

        fps_match = re.search(r"(\d+(?:\.\d+)?)\s*fps", info)
        if fps_match:
            fps_val = float(fps_match.group(1))
            if 1.0 <= fps_val <= 240.0:
                result["fps"] = fps_val
    except Exception:
        pass
    return result


def extract_frame_bytes(
    video_path: str,
    timestamp: float,
    ffmpeg_path: str,
    max_width: int = 720,
    timeout: int = 10,
) -> Optional[bytes]:
    """Extract a single JPEG frame at timestamp (seconds) via ffmpeg pipe."""
    if not ffmpeg_path or not os.path.isfile(ffmpeg_path) or not os.path.isfile(video_path):
        return None

    ts = max(0.0, float(timestamp))
    si, flags = _win_no_window()
    cmd = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{ts:.3f}",
        "-i",
        video_path,
        "-frames:v",
        "1",
        "-vf",
        f"scale='min({int(max_width)},iw)':-2",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-q:v",
        "4",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            startupinfo=si,
            creationflags=flags,
            timeout=timeout,
        )
        if proc.stdout and proc.stdout.startswith(b"\xff\xd8"):
            return proc.stdout
    except Exception:
        pass
    return None


class VideoPreviewPlayer:
    """Streams real-time JPEG frames from FFmpeg in a background thread for Tkinter preview."""

    def __init__(self, ffmpeg_path: str):
        self.ffmpeg_path = ffmpeg_path
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()

    def start(
        self,
        video_path: str,
        start_sec: float,
        on_frame: Callable[[bytes, float], None],
        on_end: Optional[Callable[[], None]] = None,
        fps: float = 20.0,
        max_width: int = 720,
    ):
        self.stop()
        if not self.ffmpeg_path or not os.path.isfile(self.ffmpeg_path) or not os.path.isfile(video_path):
            if on_end:
                on_end()
            return

        self._stop_event.clear()
        safe_fps = max(5.0, min(30.0, float(fps)))
        ts = max(0.0, float(start_sec))

        def _worker():
            si, flags = _win_no_window()
            cmd = [
                self.ffmpeg_path,
                "-hide_banner",
                "-loglevel",
                "error",
                "-re",
                "-ss",
                f"{ts:.3f}",
                "-i",
                video_path,
                "-vf",
                f"scale='min({int(max_width)},iw)':-2,fps={safe_fps:.2f}",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-q:v",
                "5",
                "pipe:1",
            ]
            proc = None
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    startupinfo=si,
                    creationflags=flags,
                )
                with self._lock:
                    self._proc = proc

                buf = bytearray()
                frame_idx = 0
                while not self._stop_event.is_set():
                    chunk = proc.stdout.read(16384)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    while True:
                        soi = buf.find(b"\xff\xd8")
                        if soi == -1:
                            buf.clear()
                            break
                        if soi > 0:
                            del buf[:soi]
                        eoi = buf.find(b"\xff\xd9", 2)
                        if eoi == -1:
                            break
                        frame_bytes = bytes(buf[: eoi + 2])
                        del buf[: eoi + 2]
                        cur_time = ts + (frame_idx / safe_fps)
                        frame_idx += 1
                        if not self._stop_event.is_set():
                            on_frame(frame_bytes, cur_time)
            except Exception:
                pass
            finally:
                if proc is not None:
                    try:
                        if proc.poll() is None:
                            proc.terminate()
                            proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                if on_end and not self._stop_event.is_set():
                    on_end()

        self._thread = threading.Thread(target=_worker, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._thread is not None and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.5)
