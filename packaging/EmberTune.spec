# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec - build via packaging/build.ps1.
# Only specific files from gui/web are bundled, never node_modules.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
WEB = os.path.join(ROOT, 'gui', 'web')
TOOLS = os.path.join(ROOT, 'build', 'tools')  # fetched and verified by build.ps1

a = Analysis(
    [os.path.join(ROOT, 'gui', 'app.py')],
    pathex=[ROOT],
    binaries=[
        (os.path.join(TOOLS, 'ffmpeg.exe'), 'tools'),
        (os.path.join(TOOLS, 'deno.exe'), 'tools'),
    ],
    datas=[
        (os.path.join(TOOLS, 'ffmpeg-LICENSE.txt'), 'tools'),
        (os.path.join(WEB, 'index.html'), 'web'),
        (os.path.join(WEB, 'icon.ico'), 'web'),
        (os.path.join(WEB, 'dist'), 'web/dist'),
        (os.path.join(WEB, 'src', 'app.js'), 'web/src'),
        (os.path.join(WEB, 'src', 'i18n.js'), 'web/src'),
    ],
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
    name='EmberTune',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX-packed binaries trigger antivirus false positives far more often.
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(WEB, 'icon.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='EmberTune',
)
