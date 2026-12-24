# -*- mode: python ; coding: utf-8 -*-
"""Especificação do PyInstaller para gerar o executável standalone do Karaokê Familiar."""

from PyInstaller.utils.hooks import collect_all, collect_data_files

yt_datas, yt_binaries, yt_hiddenimports = collect_all("yt_dlp")
cert_datas = collect_data_files("certifi")

a = Analysis(
    ["server.py"],
    pathex=[],
    binaries=yt_binaries,
    datas=[("static", "static")] + yt_datas + cert_datas,
    hiddenimports=yt_hiddenimports + ["certifi", "requests"],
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
    name="KaraokeFamiliar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
