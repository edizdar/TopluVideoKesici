"""
Toplu Video Kesici - Zaman Çevirici ve Ayrıştırıcı (time_utils.py)
"""
import re
from typing import List, Tuple

def parse_time_to_seconds(val_str: str) -> float:
    """
    Kullanıcının girdiği zaman metnini saniyeye çevirir.
    Desteklenen formatlar:
      - 4 veya 4.5 -> 4.0 veya 4.5 sn
      - 00:04 veya 0:04 -> 4 sn
      - 04:00 -> Eğer kullanıcı 4 dakika veya 4 saniye girdiyse:
      - 01:20:30 -> 1 saat 20 dk 30 sn
      - 01:20:30.500 -> saliseli format
    """
    if val_str is None:
        return 0.0
    
    val = str(val_str).strip().replace(',', '.')
    if not val:
        return 0.0

    # Sadece sayı girildiyse (örn: 4, 4.5, 120)
    try:
        return max(0.0, float(val))
    except ValueError:
        pass

    # ':' ile ayrılmış formatlar (HH:MM:SS veya MM:SS)
    parts = val.split(':')
    try:
        if len(parts) == 2:
            # MM:SS veya SS:MS
            minutes = float(parts[0])
            seconds = float(parts[1])
            return max(0.0, minutes * 60.0 + seconds)
        elif len(parts) == 3:
            # HH:MM:SS
            hours = float(parts[0])
            minutes = float(parts[1])
            seconds = float(parts[2])
            return max(0.0, hours * 3600.0 + minutes * 60.0 + seconds)
    except ValueError:
        raise ValueError(f"Geçersiz zaman formatı: '{val_str}'. Örnek formatlar: '4', '00:04', '01:30' veya '00:01:30'")

    raise ValueError(f"Geçersiz zaman formatı: '{val_str}'")

def seconds_to_microseconds(seconds: float) -> int:
    """Saniyeyi Avidemux mikrosaniyesine (us) çevirir."""
    return int(round(seconds * 1_000_000))

def format_seconds_to_hhmmss(seconds: float) -> str:
    """Saniyeyi '00:00:04.000' formatına dönüştürür."""
    if seconds < 0:
        seconds = 0
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:06.3f}"

def format_microseconds_to_hhmmss(us: int) -> str:
    """Mikrosaniyeyi '00:00:04.000' formatına dönüştürür."""
    return format_seconds_to_hhmmss(us / 1_000_000.0)


def compute_kept_segments(
    start_sec: float,
    end_sec: float,
    exclude_ranges: List[Tuple[float, float]],
    min_seg_sec: float = 0.05,
) -> List[Tuple[float, float]]:
    """
    Compute kept (start, end) segments inside [start_sec, end_sec]
    by subtracting overlapping/merged exclude_ranges.
    """
    start = max(0.0, float(start_sec))
    end = max(0.0, float(end_sec))
    if end - start < min_seg_sec:
        return []

    clamped: List[Tuple[float, float]] = []
    for ex_s, ex_e in exclude_ranges:
        s = max(start, float(ex_s))
        e = min(end, float(ex_e))
        if e > s:
            clamped.append((s, e))

    if not clamped:
        return [(start, end)]

    clamped.sort(key=lambda r: (r[0], r[1]))
    merged: List[Tuple[float, float]] = [clamped[0]]
    for s, e in clamped[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))

    kept: List[Tuple[float, float]] = []
    cursor = start
    for ex_s, ex_e in merged:
        if ex_s - cursor >= min_seg_sec:
            kept.append((cursor, ex_s))
        cursor = max(cursor, ex_e)

    if end - cursor >= min_seg_sec:
        kept.append((cursor, end))

    return kept
