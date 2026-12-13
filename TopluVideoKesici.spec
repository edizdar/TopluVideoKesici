# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['d:/Projeler/Projeler/TopluVideoKesici/main.py'],
    pathex=[],
    binaries=[('d:/Projeler/Projeler/TopluVideoKesici/build/ffmpeg.exe', '.')],
    datas=[('d:/Projeler/Projeler/TopluVideoKesici/assets', 'assets'), ('d:/Projeler/Projeler/TopluVideoKesici/build/avidemux', 'avidemux')],
    hiddenimports=['PIL.ImageTk'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='TopluVideoKesici',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['d:/Projeler/Projeler/TopluVideoKesici/assets/icon.ico'],
)
