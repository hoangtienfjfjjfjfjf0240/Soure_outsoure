import glob
import os
import posixpath
import re
import sys


APP_DIRECTORY_NAME = "AutoResizeTool"


def application_data_dir(platform=None, home=None, local_app_data=None):
    platform = platform or sys.platform
    home = home or os.path.expanduser("~")
    if platform == "darwin":
        return posixpath.join(home, "Library", "Application Support", APP_DIRECTORY_NAME)
    if platform == "win32":
        return os.path.join(local_app_data or os.environ.get("LOCALAPPDATA") or home, APP_DIRECTORY_NAME)
    return os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"),
        APP_DIRECTORY_NAME,
    )


def default_resize_output_root(platform=None, home=None):
    platform = platform or sys.platform
    home = home or os.path.expanduser("~")
    if platform == "darwin":
        return posixpath.join(home, "Movies", APP_DIRECTORY_NAME, "Output")
    if platform == "win32":
        system_drive = os.environ.get("SystemDrive", "C:") + os.sep
        return os.path.join(system_drive, "AutoResizeOutput")
    return os.path.join(home, "Videos", APP_DIRECTORY_NAME, "Output")


def mac_shared_drives_root(home=None, candidates=None):
    home = home or os.path.expanduser("~")
    if candidates is None:
        candidates = []
        candidates.extend(glob.glob(os.path.join(
            home,
            "Library",
            "CloudStorage",
            "GoogleDrive-*",
            "Shared drives",
        )))
        candidates.extend([
            "/Volumes/GoogleDrive/Shared drives",
            "/Volumes/GoogleDrive/Shared Drives",
        ])
    return next((path for path in candidates if os.path.isdir(path)), "")


def configured_path_for_platform(path, platform=None, shared_drives_root=""):
    """Translate a Windows Google Shared Drives path when running on macOS."""
    value = str(path or "").strip()
    platform = platform or sys.platform
    if not value or platform != "darwin":
        return value

    normalized = value.replace("\\", "/")
    match = re.match(r"^[A-Za-z]:/Shared drives(?:/(.*))?$", normalized, re.IGNORECASE)
    if not match:
        return value
    shared_root = shared_drives_root or mac_shared_drives_root()
    if not shared_root:
        return value
    relative = match.group(1) or ""
    return posixpath.join(shared_root, *[part for part in relative.split("/") if part])
