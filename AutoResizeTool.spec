# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all

PYTHON_HOME = sys.base_prefix
PYTHON_DLLS = os.path.join(PYTHON_HOME, 'DLLs')
PROJECT_DIR = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(PYTHON_HOME, 'Lib', 'tkinter'), 'tkinter'),
    (os.path.join(PYTHON_HOME, 'tcl', 'tcl8.6'), '_tcl_data'),
    (os.path.join(PYTHON_HOME, 'tcl', 'tk8.6'), '_tk_data'),
    (os.path.join(PROJECT_DIR, 'config.json'), '.'),
    (os.path.join(PROJECT_DIR, 'custom_links.json'), '.'),
]
binaries = [
    (os.path.join(PYTHON_DLLS, '_tkinter.pyd'), '.'),
    (os.path.join(PYTHON_DLLS, 'tcl86t.dll'), '.'),
    (os.path.join(PYTHON_DLLS, 'tk86t.dll'), '.'),
]
hiddenimports = ['_tkinter', 'tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox', 'tkinter.colorchooser']
tmp_ret = collect_all('tkinterdnd2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

ffmpeg_bin = os.path.join(PROJECT_DIR, 'bin')
for exe_name in ('ffmpeg.exe', 'ffprobe.exe'):
    exe_path = os.path.join(ffmpeg_bin, exe_name)
    if os.path.isfile(exe_path):
        binaries.append((exe_path, 'bin'))


a = Analysis(
    [os.path.join(PROJECT_DIR, 'Resize_Ver5_Comment.pyw')],
    pathex=[PROJECT_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    name='AutoResizeTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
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
    upx=True,
    upx_exclude=[],
    name='AutoResizeTool',
)
