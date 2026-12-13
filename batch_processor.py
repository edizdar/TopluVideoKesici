"""
Toplu Video Kesici - Toplu İşlem Yöneticisi (batch_processor.py)
Klasör ve dosya listelerini sırayla video kesim motoru ile işler.
"""
import os
import time
from typing import List, Callable, Optional, Dict, Any, Set

SUPPORTED_EXTENSIONS = {
    ".mp4", ".m4v", ".mkv", ".mov", ".avi", ".ts", ".m2ts", ".flv", ".webm", ".wmv"
}


def scan_videos(folder_path: str, recursive: bool = False) -> List[str]:
    """Belirtilen klasördeki desteklenen video dosyalarını bulur."""
    videos = []
    if not os.path.isdir(folder_path):
        return videos

    if recursive:
        for root, dirs, files in os.walk(folder_path):
            # _kesilenler klasörlerini yoksay
            dirs[:] = [d for d in dirs if "_kesilenler" not in d.lower()]
            if "_kesilenler" in os.path.basename(root).lower():
                continue
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in SUPPORTED_EXTENSIONS and not f.startswith("."):
                    videos.append(os.path.abspath(os.path.join(root, f)))
    else:
        for item in os.listdir(folder_path):
            full_path = os.path.join(folder_path, item)
            if os.path.isfile(full_path):
                ext = os.path.splitext(item)[1].lower()
                if ext in SUPPORTED_EXTENSIONS and not item.startswith("."):
                    videos.append(os.path.abspath(full_path))

    videos.sort()
    return videos


def resolve_safe_output_path(
    input_path: str,
    target_dir: str,
    suffix: str,
    used_targets: Set[str],
    output_ext: Optional[str] = None,
) -> str:
    """
    Build a safe output file path that never overwrites input_path
    and avoids collisions when multiple files map to the same output name.
    """
    fname = os.path.basename(input_path)
    name_no_ext, src_ext = os.path.splitext(fname)
    ext = output_ext if (output_ext and output_ext != "original") else src_ext
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    effective_suffix = suffix if suffix else ""

    candidate = os.path.abspath(os.path.join(target_dir, f"{name_no_ext}{effective_suffix}{ext}"))
    norm_input = os.path.normcase(os.path.abspath(input_path))

    if os.path.normcase(candidate) == norm_input:
        candidate = os.path.abspath(os.path.join(target_dir, f"{name_no_ext}_cut{ext}"))

    counter = 2
    base_candidate = candidate
    while os.path.normcase(candidate) in used_targets or os.path.normcase(candidate) == norm_input:
        stem, c_ext = os.path.splitext(os.path.basename(base_candidate))
        candidate = os.path.abspath(os.path.join(target_dir, f"{stem}_{counter}{c_ext}"))
        counter += 1

    used_targets.add(os.path.normcase(candidate))
    return candidate


class BatchProcessor:
    def __init__(self, cutter: Any):
        self.cutter = cutter
        self._is_cancelled = False
        self._is_running = False

    def cancel(self):
        """Devam eden toplu işlemi durdurur."""
        self._is_cancelled = True

    @property
    def is_running(self) -> bool:
        return self._is_running

    def process(
        self,
        video_files: List[str],
        output_dir: Optional[str] = None,
        use_source_subfolder: bool = True,
        suffix: str = "_kesilmis",
        start_seconds: float = 0.0,
        end_seconds: Optional[float] = 4.0,
        output_format: str = "original",
        on_start: Optional[Callable[[int], None]] = None,
        on_progress: Optional[Callable[[int, int, str, float], None]] = None,
        on_file_start: Optional[Callable[[int, int, str, float], None]] = None,
        on_file_done: Optional[Callable[[int, int, str, str, bool, str, float], None]] = None,
        on_finish: Optional[Callable[[int, int, int, float], None]] = None,
    ) -> Dict[str, Any]:
        """
        Video listesini sırayla keser.
        """
        self._is_cancelled = False
        self._is_running = True

        total = len(video_files)
        success_count = 0
        error_count = 0
        t_batch_start = time.time()
        used_targets: Set[str] = set()

        try:
            if on_start:
                on_start(total)

            for idx, input_path in enumerate(video_files, start=1):
                if self._is_cancelled:
                    break

                folder, fname = os.path.split(input_path)
                if use_source_subfolder or not output_dir:
                    target_dir = os.path.join(folder, "_kesilenler")
                else:
                    target_dir = os.path.abspath(output_dir)

                target_path = resolve_safe_output_path(
                    input_path=input_path,
                    target_dir=target_dir,
                    suffix=suffix,
                    used_targets=used_targets,
                    output_ext=output_format,
                )

                pct = ((idx - 1) / total) * 100.0 if total > 0 else 0.0
                if on_progress:
                    on_progress(idx, total, fname, pct)
                if on_file_start:
                    on_file_start(idx, total, input_path, pct)

                ok, msg, elapsed = self.cutter.cut_video(
                    input_file=input_path,
                    output_file=target_path,
                    start_seconds=start_seconds,
                    end_seconds=end_seconds,
                )

                if ok:
                    success_count += 1
                else:
                    error_count += 1

                if on_file_done:
                    on_file_done(idx, total, input_path, target_path, ok, msg, elapsed)
        finally:
            self._is_running = False

        total_time = time.time() - t_batch_start
        if on_finish:
            on_finish(total, success_count, error_count, total_time)

        return {
            "total": total,
            "processed": success_count + error_count,
            "success": success_count,
            "errors": error_count,
            "total_time": total_time,
            "cancelled": self._is_cancelled,
        }
