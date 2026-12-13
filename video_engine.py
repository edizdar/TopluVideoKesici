"""
Unified lossless video cutting engine supporting bundled/portable FFmpeg and optional Avidemux.
"""
import os
import sys
import shutil
import subprocess
import time
import tempfile
from typing import List, Optional, Tuple

from app_paths import get_resource_path, get_app_dir
from avidemux_engine import AvidemuxCutter


def find_ffmpeg_exe(custom_path: Optional[str] = None) -> Optional[str]:
    """Locate ffmpeg executable from custom path, bundled resource, imageio-ffmpeg, or PATH."""
    if custom_path and os.path.isfile(custom_path):
        return os.path.abspath(custom_path)

    # 1. Bundled inside PyInstaller _MEIPASS or next to executable
    for candidate in (
        get_resource_path("ffmpeg.exe"),
        os.path.join(get_app_dir(), "ffmpeg.exe"),
        get_resource_path("ffmpeg"),
    ):
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)

    # 2. imageio-ffmpeg package (when running from Python source)
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return os.path.abspath(exe)
    except Exception:
        pass

    # 3. System PATH
    which_exe = shutil.which("ffmpeg")
    if which_exe and os.path.isfile(which_exe):
        return os.path.abspath(which_exe)

    return None


class FFmpegCutter:
    """Lossless stream-copy video trimmer powered by FFmpeg."""

    def __init__(self, ffmpeg_path: Optional[str] = None):
        self.ffmpeg_path = find_ffmpeg_exe(ffmpeg_path)

    def is_available(self) -> bool:
        return self.ffmpeg_path is not None and os.path.isfile(self.ffmpeg_path)

    def _build_cmd(
        self,
        input_file: str,
        output_file: str,
        start_seconds: float,
        end_seconds: Optional[float],
        map_all_streams: bool = True,
    ) -> list:
        cmd = [self.ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error"]
        if start_seconds > 0:
            cmd.extend(["-ss", f"{start_seconds:.3f}"])
        cmd.extend(["-i", input_file])

        if end_seconds is not None and end_seconds > 0:
            duration = end_seconds - max(0.0, start_seconds)
            cmd.extend(["-t", f"{duration:.3f}"])

        if map_all_streams:
            cmd.extend(["-map", "0"])
        else:
            cmd.extend(["-map", "0:v?", "-map", "0:a?"])

        cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])

        ext = os.path.splitext(output_file)[1].lower()
        if ext in (".mp4", ".m4v", ".mov"):
            cmd.extend(["-movflags", "+faststart"])

        cmd.append(output_file)
        return cmd

    def _run_ffmpeg(self, cmd: list, timeout: int) -> subprocess.CompletedProcess:
        startupinfo = None
        creationflags = 0
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            creationflags = subprocess.CREATE_NO_WINDOW

        return subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            creationflags=creationflags,
            timeout=timeout,
        )

    def cut_video(
        self,
        input_file: str,
        output_file: str,
        start_seconds: float = 0.0,
        end_seconds: Optional[float] = None,
        timeout: int = 120,
    ) -> Tuple[bool, str, float]:
        if not self.is_available():
            return False, "FFmpeg bulunamadı / FFmpeg not found.", 0.0

        if not os.path.isfile(input_file):
            return False, f"Kaynak dosya mevcut değil / Source file missing: {input_file}", 0.0

        start_sec = max(0.0, float(start_seconds))
        if end_seconds is not None and end_seconds > 0:
            if end_seconds <= start_sec:
                return False, "Bitiş süresi başlangıç süresinden büyük olmalıdır / End time must exceed start time.", 0.0

        output_dir = os.path.dirname(os.path.abspath(output_file))
        os.makedirs(output_dir, exist_ok=True)

        t_start = time.time()
        try:
            cmd = self._build_cmd(input_file, output_file, start_sec, end_seconds, map_all_streams=True)
            proc = self._run_ffmpeg(cmd, timeout)

            # Retry with video+audio only if -map 0 failed (e.g., unsupported data/timecode stream in MP4)
            if proc.returncode != 0 or not (os.path.isfile(output_file) and os.path.getsize(output_file) > 0):
                if os.path.isfile(output_file):
                    try:
                        os.remove(output_file)
                    except OSError:
                        pass
                cmd_fallback = self._build_cmd(input_file, output_file, start_sec, end_seconds, map_all_streams=False)
                proc = self._run_ffmpeg(cmd_fallback, timeout)

            elapsed = time.time() - t_start
            if proc.returncode == 0 and os.path.isfile(output_file) and os.path.getsize(output_file) > 0:
                return True, f"OK ({elapsed:.2f} sn)", elapsed

            if os.path.isfile(output_file) and os.path.getsize(output_file) == 0:
                try:
                    os.remove(output_file)
                except OSError:
                    pass

            err_msg = (proc.stderr or proc.stdout or "").strip()[-400:]
            return False, f"FFmpeg hata / error: {err_msg or 'Unknown error'}", elapsed

        except subprocess.TimeoutExpired:
            return False, f"Zaman aşımı / Timeout ({timeout} sn).", time.time() - t_start
        except Exception as e:
            return False, f"Hata / Error: {str(e)}", time.time() - t_start

    def cut_video_segments(
        self,
        input_file: str,
        output_file: str,
        kept_segments: List[Tuple[float, float]],
        timeout: int = 180,
    ) -> Tuple[bool, str, float]:
        """Cut multiple kept (start_sec, end_sec) segments and merge losslessly via FFmpeg concat."""
        if not self.is_available():
            return False, "FFmpeg bulunamadı / FFmpeg not found.", 0.0
        if not os.path.isfile(input_file):
            return False, f"Kaynak dosya mevcut değil / Source file missing: {input_file}", 0.0
        if not kept_segments:
            return False, "Kaydedilecek bölüm kalmadı / No kept segments.", 0.0
        if len(kept_segments) == 1:
            return self.cut_video(
                input_file=input_file,
                output_file=output_file,
                start_seconds=kept_segments[0][0],
                end_seconds=kept_segments[0][1],
                timeout=timeout,
            )

        t_start = time.time()
        output_dir = os.path.dirname(os.path.abspath(output_file))
        os.makedirs(output_dir, exist_ok=True)
        ext = os.path.splitext(output_file)[1] or os.path.splitext(input_file)[1] or ".mp4"

        with tempfile.TemporaryDirectory(prefix="ffmpeg_parts_") as tmp_dir:
            part_files: List[str] = []
            for idx, (seg_s, seg_e) in enumerate(kept_segments):
                part_path = os.path.join(tmp_dir, f"part_{idx:03d}{ext}")
                ok, msg, _ = self.cut_video(
                    input_file=input_file,
                    output_file=part_path,
                    start_seconds=seg_s,
                    end_seconds=seg_e,
                    timeout=timeout,
                )
                if not ok:
                    return False, msg, time.time() - t_start
                part_files.append(part_path)

            concat_list = os.path.join(tmp_dir, "concat_list.txt")
            with open(concat_list, "w", encoding="utf-8") as f:
                for p in part_files:
                    escaped = p.replace("\\", "/").replace("'", "'\\''")
                    f.write(f"file '{escaped}'\n")

            cmd = [
                self.ffmpeg_path,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                concat_list,
                "-c",
                "copy",
            ]
            if ext.lower() in (".mp4", ".m4v", ".mov"):
                cmd.extend(["-movflags", "+faststart"])
            cmd.append(output_file)

            try:
                proc = self._run_ffmpeg(cmd, timeout)
                elapsed = time.time() - t_start
                if proc.returncode == 0 and os.path.isfile(output_file) and os.path.getsize(output_file) > 0:
                    return True, f"OK ({elapsed:.2f} sn)", elapsed
                err_msg = (proc.stderr or proc.stdout or "").strip()[-400:]
                return False, f"FFmpeg concat hata / error: {err_msg or 'Unknown error'}", elapsed
            except subprocess.TimeoutExpired:
                return False, f"Zaman aşımı / Timeout ({timeout} sn).", time.time() - t_start
            except Exception as e:
                return False, f"Hata / Error: {str(e)}", time.time() - t_start


class UnifiedVideoCutter:
    """Facade selecting FFmpeg (portable default) or Avidemux based on engine_mode."""

    def __init__(
        self,
        engine_mode: str = "auto",
        avidemux_path: Optional[str] = None,
        ffmpeg_path: Optional[str] = None,
    ):
        self.engine_mode = engine_mode if engine_mode in ("auto", "ffmpeg", "avidemux") else "auto"
        self.ffmpeg = FFmpegCutter(ffmpeg_path)
        self.avidemux = AvidemuxCutter(avidemux_path)

    def set_avidemux_path(self, path: Optional[str]):
        self.avidemux = AvidemuxCutter(path)

    def set_engine_mode(self, mode: str):
        if mode in ("auto", "ffmpeg", "avidemux"):
            self.engine_mode = mode

    def _resolve_cutter(self):
        if self.engine_mode == "ffmpeg":
            return self.ffmpeg if self.ffmpeg.is_available() else None
        if self.engine_mode == "avidemux":
            return self.avidemux if self.avidemux.is_available() else None
        # auto: prefer bundled Avidemux for lossless cutting, fall back to FFmpeg
        if self.avidemux.is_available():
            return self.avidemux
        if self.ffmpeg.is_available():
            return self.ffmpeg
        return None

    def get_ffmpeg_path(self) -> Optional[str]:
        return self.ffmpeg.ffmpeg_path

    def is_available(self) -> bool:
        return self._resolve_cutter() is not None

    def get_active_engine_name(self) -> str:
        cutter = self._resolve_cutter()
        if cutter is self.ffmpeg:
            return "FFmpeg"
        if cutter is self.avidemux:
            return "Avidemux"
        return "None"

    def get_active_engine_path(self) -> Optional[str]:
        cutter = self._resolve_cutter()
        if cutter is self.ffmpeg:
            return self.ffmpeg.ffmpeg_path
        if cutter is self.avidemux:
            return self.avidemux.avidemux_path
        return None

    def cut_video(
        self,
        input_file: str,
        output_file: str,
        start_seconds: float = 0.0,
        end_seconds: Optional[float] = None,
        timeout: int = 120,
    ) -> Tuple[bool, str, float]:
        cutter = self._resolve_cutter()
        if cutter is None:
            return False, "Aktif kesim motoru bulunamadı / No active cutting engine found.", 0.0
        return cutter.cut_video(
            input_file=input_file,
            output_file=output_file,
            start_seconds=start_seconds,
            end_seconds=end_seconds,
            timeout=timeout,
        )

    def cut_video_segments(
        self,
        input_file: str,
        output_file: str,
        kept_segments: List[Tuple[float, float]],
        timeout: int = 180,
    ) -> Tuple[bool, str, float]:
        cutter = self._resolve_cutter()
        if cutter is None:
            return False, "Aktif kesim motoru bulunamadı / No active cutting engine found.", 0.0
        return cutter.cut_video_segments(
            input_file=input_file,
            output_file=output_file,
            kept_segments=kept_segments,
            timeout=timeout,
        )
