"""
Build script for producing standalone portable TopluVideoKesici.exe via PyInstaller.
Bundles assets/, ffmpeg.exe (from imageio-ffmpeg), and Avidemux 2.8 inside a single-file executable.
"""
import os
import sys
import shutil
import subprocess

from avidemux_engine import DEFAULT_AVIDEMUX_PATHS


def _find_avidemux_dir() -> str:
    for candidate in DEFAULT_AVIDEMUX_PATHS:
        if os.path.isfile(candidate):
            return os.path.dirname(candidate)
    raise FileNotFoundError("Avidemux installation directory not found for bundling!")


def _stage_avidemux(src_dir: str, dest_dir: str):
    """Copy Avidemux runtime files into build/avidemux excluding uninstall.exe and shaderDemo."""
    if os.path.isdir(dest_dir):
        shutil.rmtree(dest_dir)
    ignore = shutil.ignore_patterns("uninstall.exe", "shaderDemo", "ChangeLog.html", "Build-Info.txt")
    shutil.copytree(src_dir, dest_dir, ignore=ignore)


def build():
    root = os.path.dirname(os.path.abspath(__file__))
    assets_dir = os.path.join(root, "assets")
    build_dir = os.path.join(root, "build")
    dist_dir = os.path.join(root, "dist")
    os.makedirs(build_dir, exist_ok=True)

    # 1. Ensure assets exist
    ico_path = os.path.join(assets_dir, "icon.ico")
    if not os.path.isfile(ico_path):
        import generate_assets
        generate_assets.generate_all(assets_dir)

    # 2. Locate FFmpeg binary and stage as build/ffmpeg.exe
    import imageio_ffmpeg
    src_ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    if not src_ffmpeg or not os.path.isfile(src_ffmpeg):
        raise FileNotFoundError("imageio_ffmpeg binary not found!")

    staged_ffmpeg = os.path.join(build_dir, "ffmpeg.exe")
    shutil.copy2(src_ffmpeg, staged_ffmpeg)

    # 3. Stage Avidemux 2.8 runtime directory
    avidemux_src = _find_avidemux_dir()
    staged_avidemux = os.path.join(build_dir, "avidemux")
    print(f"Staging Avidemux from {avidemux_src}...")
    _stage_avidemux(avidemux_src, staged_avidemux)

    # 4. Run PyInstaller
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", "TopluVideoKesici",
        "--icon", ico_path,
        "--hidden-import", "PIL.ImageTk",
        "--add-data", f"{assets_dir};assets",
        "--add-binary", f"{staged_ffmpeg};.",
        "--add-data", f"{staged_avidemux};avidemux",
        os.path.join(root, "main.py"),
    ]

    print("Running PyInstaller (bundling Avidemux + FFmpeg)...")
    subprocess.run(cmd, cwd=root, check=True)

    out_exe = os.path.join(dist_dir, "TopluVideoKesici.exe")
    if not os.path.isfile(out_exe):
        raise RuntimeError(f"Expected output EXE not found: {out_exe}")

    size_mb = os.path.getsize(out_exe) / (1024 * 1024)
    print(f"SUCCESS: {out_exe} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    build()
