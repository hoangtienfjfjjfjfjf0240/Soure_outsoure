# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all

PYTHON_HOME = sys.base_prefix
PYTHON_DLLS = os.path.join(PYTHON_HOME, 'DLLs')

datas = [
    (os.path.join(PYTHON_HOME, 'Lib', 'tkinter'), 'tkinter'),
    (os.path.join(PYTHON_HOME, 'tcl', 'tcl8.6'), '_tcl_data'),
    (os.path.join(PYTHON_HOME, 'tcl', 'tk8.6'), '_tk_data'),
]
binaries = [
    (os.path.join(PYTHON_DLLS, '_tkinter.pyd'), '.'),
    (os.path.join(PYTHON_DLLS, 'tcl86t.dll'), '.'),
    (os.path.join(PYTHON_DLLS, 'tk86t.dll'), '.'),
]
hiddenimports = ['_tkinter', 'tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox', 'tkinter.colorchooser']
tmp_ret = collect_all('tkinterdnd2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

ffmpeg_bin = r'C:\ffmpeg\bin'
for exe_name in ('ffmpeg.exe', 'ffprobe.exe'):
    exe_path = os.path.join(ffmpeg_bin, exe_name)
    if os.path.isfile(exe_path):
        binaries.append((exe_path, 'bin'))


a = Analysis(
    ['D:\\QUet\\tool_resize\\Resize_Ver5_Comment.pyw'],
    pathex=[],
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
