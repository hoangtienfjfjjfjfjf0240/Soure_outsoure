# -*- mode: python ; coding: utf-8 -*-
import os
import shutil
from PyInstaller.utils.hooks import collect_all


PROJECT_DIR = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(PROJECT_DIR, "config.json"), "."),
    (os.path.join(PROJECT_DIR, "custom_links.json"), "."),
]
binaries = []
hiddenimports = [
    "_tkinter",
    "tkinter",
    "tkinter.ttk",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "tkinter.colorchooser",
]

tkdnd_datas, tkdnd_binaries, tkdnd_hidden = collect_all("tkinterdnd2")
datas += tkdnd_datas
binaries += tkdnd_binaries
hiddenimports += tkdnd_hidden

ffmpeg_bin = os.environ.get("FFMPEG_BIN_DIR", "")
for executable_name in ("ffmpeg", "ffprobe"):
    executable_path = (
        os.path.join(ffmpeg_bin, executable_name)
        if ffmpeg_bin
        else shutil.which(executable_name)
    )
    if not executable_path or not os.path.isfile(executable_path):
        raise SystemExit(f"Missing macOS dependency: {executable_name}")
    binaries.append((executable_path, "bin"))


a = Analysis(
    [os.path.join(PROJECT_DIR, "Resize_Ver5_Comment.pyw")],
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
    name="AutoResizeTool",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="arm64",
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="AutoResizeTool",
)
app = BUNDLE(
    coll,
    name="AutoResizeTool.app",
    bundle_identifier="com.ikame.autoresizetool",
    info_plist={
        "CFBundleDisplayName": "Auto Resize Tool",
        "LSMinimumSystemVersion": "12.0",
        "LSArchitecturePriority": ["arm64"],
        "NSHighResolutionCapable": True,
    },
)
