"""
Toplu Video Kesici - Avidemux Motoru (avidemux_engine.py)
Avidemux CLI kullanarak videoları kayıpsız (stream copy / doğrudan kopyalama) keser.
"""
import os
import sys
import json
import tempfile
import subprocess
import time
from typing import List, Optional, Tuple

from app_paths import get_resource_path, get_app_dir

DEFAULT_AVIDEMUX_PATHS = [
    r"C:\Program Files\Avidemux 2.8 - 64 bits\avidemux_cli.exe",
    r"C:\Program Files\Avidemux 2.8\avidemux_cli.exe",
    r"C:\Program Files (x86)\Avidemux 2.8\avidemux_cli.exe",
    r"C:\Program Files\Avidemux\avidemux_cli.exe",
    r"D:\Kurulan\Avidemux 2.8 - 64 bits\avidemux_cli.exe",
    r"D:\Kurulan\Avidemux 2.8 - 64 bits\avidemux.exe",
]

CONTAINER_MAP = {
    ".mp4": "MP4",
    ".m4v": "MP4",
    ".mkv": "MKV",
    ".mov": "MOV",
    ".avi": "AVI",
    ".ts": "ffTS",
    ".m2ts": "ffTS",
    ".flv": "FLV",
    ".webm": "WebM",
}


def find_avidemux_cli(custom_path: Optional[str] = None) -> Optional[str]:
    """Avidemux CLI veya GUI çalıştırılabilir dosyasını bulur."""
    if custom_path and os.path.isfile(custom_path):
        return os.path.abspath(custom_path)

    # 1. Bundled inside PyInstaller _MEIPASS or next to executable
    for bundled in (
        get_resource_path(os.path.join("avidemux", "avidemux_cli.exe")),
        os.path.join(get_app_dir(), "avidemux", "avidemux_cli.exe"),
    ):
        if os.path.isfile(bundled):
            return os.path.abspath(bundled)

    # 2. Standard installed locations
    for path in DEFAULT_AVIDEMUX_PATHS:
        if os.path.isfile(path):
            return os.path.abspath(path)

    # 3. System PATH
    for name in ["avidemux_cli.exe", "avidemux.exe", "avidemux_cli", "avidemux"]:
        for p in os.environ.get("PATH", "").split(os.pathsep):
            candidate = os.path.join(p, name)
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)

    return None


def get_container_type(filename: str) -> str:
    """Dosya uzantısına göre Avidemux konteyner adını döndürür."""
    ext = os.path.splitext(filename)[1].lower()
    return CONTAINER_MAP.get(ext, "MP4")


def _tinypy_quote(value: str) -> str:
    """Safely quote a string literal for TinyPy scripts."""
    return json.dumps(value, ensure_ascii=False)


def build_tinypy_script(
    input_path: str,
    output_path: str,
    start_us: int,
    end_us: Optional[int],
    container: Optional[str] = None,
) -> str:
    """
    Avidemux TinyPy kesim betiği oluşturur.
    start_us ve end_us mikrosaniye (us) cinsindendir.
    end_us None veya 0 ise videonun sonuna kadar alır.
    """
    clean_input = os.path.abspath(input_path).replace("\\", "/")
    clean_output = os.path.abspath(output_path).replace("\\", "/")
    quoted_input = _tinypy_quote(clean_input)
    quoted_output = _tinypy_quote(clean_output)

    if not container:
        container = get_container_type(output_path)

    quoted_container = _tinypy_quote(container)
    container_stmt = (
        f'adm.setContainer({quoted_container}, "muxerType=0", "optimize=1")'
        if container == "MP4"
        else f"adm.setContainer({quoted_container})"
    )

    script_lines = [
        "#PY  <- Needed to identify #",
        "adm = Avidemux()",
        f"if not adm.loadVideo({quoted_input}):",
        f'    raise("Video yuklenemedi")',
        "",
        "total_dur = adm.markerB",
        f"start_val = int({int(start_us)})",
    ]

    if end_us is not None and end_us > 0:
        script_lines.append(f"end_val = int({int(end_us)})")
    else:
        script_lines.append("end_val = total_dur")

    script_lines.extend([
        "if start_val >= total_dur:",
        '    raise("Baslangic zamani video suresinden buyuk!")',
        "if end_val > total_dur:",
        "    end_val = total_dur",
        "if end_val <= start_val:",
        '    raise("Bitis zamani baslangic zamanindan kucuk veya esit olamaz!")',
        "",
        "adm.markerA = start_val",
        "adm.markerB = end_val",
        'adm.videoCodec("Copy")',
        "",
        "# Tum ses parcalarini kayipsiz koru",
        "tracks = adm.audioTotalTracksCount()",
        "if tracks > 0:",
        "    adm.audioClearTracks()",
        "    for i in range(tracks):",
        "        adm.audioAddTrack(i)",
        '        adm.audioCodec(i, "copy")',
        "",
        container_stmt,
        f"if not adm.save({quoted_output}):",
        '    raise("Video kaydedilemedi")',
        'print("[ADM_SUCCESS]")',
    ])

    return "\n".join(script_lines)


def build_tinypy_segments_script(
    input_path: str,
    output_path: str,
    segments_us: List[Tuple[int, int]],
    container: Optional[str] = None,
) -> str:
    """
    Build an Avidemux TinyPy script that keeps multiple (start_us, end_us) segments
    and writes them into a single lossless output file.
    """
    clean_input = os.path.abspath(input_path).replace("\\", "/")
    clean_output = os.path.abspath(output_path).replace("\\", "/")
    quoted_input = _tinypy_quote(clean_input)
    quoted_output = _tinypy_quote(clean_output)

    if not container:
        container = get_container_type(output_path)

    quoted_container = _tinypy_quote(container)
    container_stmt = (
        f'adm.setContainer({quoted_container}, "muxerType=0", "optimize=1")'
        if container == "MP4"
        else f"adm.setContainer({quoted_container})"
    )

    script_lines = [
        "#PY  <- Needed to identify #",
        "adm = Avidemux()",
        f"if not adm.loadVideo({quoted_input}):",
        '    raise("Video yuklenemedi")',
        "",
        "total_dur = adm.markerB",
        "adm.clearSegments()",
        "kept_total = 0",
    ]

    for s_us, e_us in segments_us:
        script_lines.extend([
            f"s_val = max(0, int({int(s_us)}))",
            f"e_val = min(total_dur, int({int(e_us)}))",
            "if e_val > s_val:",
            "    adm.addSegment(0, s_val, e_val - s_val)",
            "    kept_total += (e_val - s_val)",
        ])

    script_lines.extend([
        "if kept_total <= 0:",
        '    raise("Kaydedilecek gecerli bolum kalmadi!")',
        "adm.markerA = 0",
        "adm.markerB = kept_total",
        'adm.videoCodec("Copy")',
        "",
        "tracks = adm.audioTotalTracksCount()",
        "if tracks > 0:",
        "    adm.audioClearTracks()",
        "    for i in range(tracks):",
        "        adm.audioAddTrack(i)",
        '        adm.audioCodec(i, "copy")',
        "",
        container_stmt,
        f"if not adm.save({quoted_output}):",
        '    raise("Video kaydedilemedi")',
        'print("[ADM_SUCCESS]")',
    ])

    return "\n".join(script_lines)


class AvidemuxCutter:
    def __init__(self, avidemux_path: Optional[str] = None):
        self.avidemux_path = find_avidemux_cli(avidemux_path)

    def is_available(self) -> bool:
        return self.avidemux_path is not None and os.path.isfile(self.avidemux_path)

    def _run_tinypy_script(
        self,
        input_file: str,
        output_file: str,
        script_content: str,
        timeout: int,
    ) -> Tuple[bool, str, float]:
        if not self.is_available():
            return False, f"Avidemux bulunamadı! Lütfen yolu kontrol edin: {self.avidemux_path}", 0.0

        if not os.path.isfile(input_file):
            return False, f"Kaynak dosya mevcut değil: {input_file}", 0.0

        t_start = time.time()
        output_dir = os.path.dirname(os.path.abspath(output_file))
        os.makedirs(output_dir, exist_ok=True)

        fd, temp_script_path = tempfile.mkstemp(prefix="adm_cut_", suffix=".py")
        os.close(fd)

        try:
            with open(temp_script_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(script_content)

            cmd = [
                self.avidemux_path,
                "--run",
                temp_script_path,
                "--quit",
            ]

            startupinfo = None
            creationflags = 0
            if sys.platform == "win32":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0
                creationflags = subprocess.CREATE_NO_WINDOW

            proc = subprocess.run(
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

            elapsed = time.time() - t_start

            if os.path.isfile(output_file) and os.path.getsize(output_file) > 0:
                return True, f"Başarıyla kesildi ({elapsed:.2f} sn)", elapsed

            err_snippet = proc.stdout[-500:] if proc.stdout else proc.stderr[-500:]
            return False, f"Çıktı dosyası oluşmadı veya 0 bayt. Avidemux çıktısı: {err_snippet.strip()}", elapsed

        except subprocess.TimeoutExpired:
            return False, f"Zaman aşımı ({timeout} sn doldu). Video işlenemedi.", time.time() - t_start
        except Exception as e:
            return False, f"Hata oluştu: {str(e)}", time.time() - t_start
        finally:
            if os.path.isfile(temp_script_path):
                try:
                    os.remove(temp_script_path)
                except OSError:
                    pass

    def cut_video(
        self,
        input_file: str,
        output_file: str,
        start_seconds: float = 0.0,
        end_seconds: Optional[float] = None,
        timeout: int = 120,
    ) -> Tuple[bool, str, float]:
        """
        Belirtilen videoyu kayıpsız olarak keser.
        Dönüş: (başarılı_mı, mesaj, geçen_süre)
        """
        start_us = int(round(max(0.0, start_seconds) * 1_000_000))
        end_us = int(round(end_seconds * 1_000_000)) if end_seconds is not None and end_seconds > 0 else None
        script_content = build_tinypy_script(
            input_path=input_file,
            output_path=output_file,
            start_us=start_us,
            end_us=end_us,
        )
        return self._run_tinypy_script(input_file, output_file, script_content, timeout)

    def cut_video_segments(
        self,
        input_file: str,
        output_file: str,
        kept_segments: List[Tuple[float, float]],
        timeout: int = 180,
    ) -> Tuple[bool, str, float]:
        """Cut multiple kept (start_sec, end_sec) segments and save as one lossless file."""
        if not kept_segments:
            return False, "Kaydedilecek bölüm kalmadı!", 0.0
        if len(kept_segments) == 1:
            return self.cut_video(
                input_file=input_file,
                output_file=output_file,
                start_seconds=kept_segments[0][0],
                end_seconds=kept_segments[0][1],
                timeout=timeout,
            )
        segments_us = [
            (int(round(max(0.0, s) * 1_000_000)), int(round(max(0.0, e) * 1_000_000)))
            for s, e in kept_segments
        ]
        script_content = build_tinypy_segments_script(
            input_path=input_file,
            output_path=output_file,
            segments_us=segments_us,
        )
        return self._run_tinypy_script(input_file, output_file, script_content, timeout)
