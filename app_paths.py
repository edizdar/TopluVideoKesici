"""
Path resolution utilities for both source execution and PyInstaller frozen EXE.
"""
import os
import sys


def is_frozen() -> bool:
    """Return True if running inside a PyInstaller frozen bundle."""
    return bool(getattr(sys, "frozen", False))


def get_resource_path(relative_path: str) -> str:
    """Resolve a bundled resource path in _MEIPASS (frozen) or project root."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        base_dir = sys._MEIPASS
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, relative_path)


def get_app_dir() -> str:
    """Return the directory containing the executable or main source files."""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _is_dir_writable(path: str) -> bool:
    """Check whether a directory is writable without leaving stray files."""
    if not os.path.isdir(path):
        return False
    probe = os.path.join(path, ".write_probe.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(probe)
        return True
    except OSError:
        return False


def get_config_path() -> str:
    """
    Return the path to config.json.
    Prefers the application directory if writable (portable mode),
    otherwise falls back to %APPDATA%\\TopluVideoKesici\\config.json.
    """
    app_dir = get_app_dir()
    if _is_dir_writable(app_dir):
        return os.path.join(app_dir, "config.json")

    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    user_dir = os.path.join(appdata, "TopluVideoKesici")
    os.makedirs(user_dir, exist_ok=True)
    return os.path.join(user_dir, "config.json")
