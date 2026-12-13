"""
Toplu Video Kesici - Ayar Yöneticisi (settings_manager.py)
Kullanıcı tercihlerini config.json dosyasına kaydeder ve yükler.
"""
import os
import json
from typing import Optional

from app_paths import get_config_path

DEFAULT_SETTINGS = {
    "language": "TR",
    "engine": "auto",               # "auto", "ffmpeg", "avidemux"
    "avidemux_path": "",
    "cut_mode": "first_n",          # "first_n", "range", "skip_first_n"
    "first_n_seconds": 4.0,
    "range_start": "00:00:00",
    "range_end": "00:00:04",
    "use_subfolder": True,
    "suffix": "_kesilmis",
    "recursive": False,
    "output_dir": "",
    "output_format": "original",
}


def load_settings(config_path: Optional[str] = None) -> dict:
    path = config_path or get_config_path()
    settings = dict(DEFAULT_SETTINGS)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    settings.update(data)
        except Exception:
            pass
    return settings


def save_settings(settings: dict, config_path: Optional[str] = None):
    path = config_path or get_config_path()
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
