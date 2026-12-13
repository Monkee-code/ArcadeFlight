# -*- mode: python ; coding: utf-8 -*-
# Builds dist/ArcadeFlight (the exe and its _internal folder): run build.cmd, or
#   .venv\Scripts\python -m PyInstaller --noconfirm ArcadeFlight.spec


import subprocess
import sys
from pathlib import Path

subprocess.run([sys.executable, str(Path(SPECPATH) / "icon" / "make_icon.py")], check=True)

a = Analysis(
    ['flight_launcher.py'],
    pathex=[],
    binaries=[],
    datas=[('icon/ArcadeFlight-icon.png', 'icon')],
    hiddenimports=[],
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
    [],
    exclude_binaries=True,
    name='ArcadeFlight',
    icon='icon/ArcadeFlight.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='ArcadeFlight',
)
