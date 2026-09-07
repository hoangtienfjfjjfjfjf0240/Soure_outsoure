# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, colorchooser
import os
import subprocess
import shutil
import sys
import requests
import time
import re
import ssl
import threading
from datetime import datetime, timedelta
import tkinterdnd2 as dnd

from autoresize_tool.app_discovery import (
    DEFAULT_APP_DISCOVERY_ROOT,
    create_missing_standard_directories,
    discover_apps,
    merge_discovered_apps,
    missing_standard_directories,
)

from autoresize_tool.naming import (
    VIDEO_EXTS,
    asset_file_name,
    asset_folder_name,
    asset_folder_name_from_values,
    infer_structured_asset_metadata,
    initial_asset_metadata,
    path_key,
    resolve_w2w_flow_token,
    sanitize_filename,
    validate_output_naming_metadata as validate_asset_naming,
)
from autoresize_tool.media import (
    collect_local_image_assets,
    copy_files_flat,
    copy_image_assets,
    dated_upload_root,
    extract_video_thumbnail,
    image_asset_item,
    inspect_local_image_assets,
    image_folder_from_config,
    is_image_asset,
    thumbnail_folder_from_config,
    validate_image_items_for_upload,
    validate_image_source_folders,
)
from autoresize_tool.oauth import (
    clear_token as clear_oauth_token,
    load_token as load_oauth_token,
    make_session as make_oauth_session,
)
from autoresize_tool.platform_paths import (
    application_data_dir,
    configured_path_for_platform,
    default_resize_output_root,
)
from autoresize_tool.storage import (
    append_json_line,
    load_json,
    next_available_path,
    packaged_file,
    save_json_atomic,
)
from autoresize_tool.targets import build_app_target_snapshot
from autoresize_tool.theme_rules import folders_ready_for_upload

# ---- DPI aware (Windows) ----
if sys.platform == "win32":
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

# clipboard (tuỳ chọn)
try:
    import pyperclip
except Exception:
    pyperclip = None

APP_TITLE = "Auto Resize Tool - Google Drive / Drive local"
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

def app_install_dir():
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            return os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def app_base_dir():
    if getattr(sys, "frozen", False):
        data_dir = application_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        return data_dir
    return os.path.dirname(os.path.abspath(__file__))


INSTALL_DIR = app_install_dir()
BASE_DIR = app_base_dir()
RESOURCE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
CUSTOM_LINKS_FILE = os.path.join(BASE_DIR, "custom_links.json")

def mac_bundle_contents_dir():
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        return os.path.dirname(os.path.dirname(sys.executable))
    return ""


def install_packaged_defaults():
    if not getattr(sys, "frozen", False):
        return
    packaged_roots = [RESOURCE_DIR, INSTALL_DIR]
    contents_dir = mac_bundle_contents_dir()
    if contents_dir:
        packaged_roots.append(os.path.join(contents_dir, "Resources"))
    for filename in ("config.json", "custom_links.json"):
        destination = os.path.join(BASE_DIR, filename)
        source = next(
            (
                os.path.join(root_dir, filename)
                for root_dir in packaged_roots
                if os.path.isfile(os.path.join(root_dir, filename))
            ),
            "",
        )
        if os.path.exists(destination) or not os.path.isfile(source):
            continue
        try:
            shutil.copy2(source, destination)
        except OSError:
            pass

install_packaged_defaults()

def configure_ssl_trust():
    try:
        import certifi
        certifi_bundle = certifi.where()
        cache_dir = application_data_dir()
        os.makedirs(cache_dir, exist_ok=True)
        bundle_path = os.path.join(cache_dir, "windows-ca-bundle.pem")

        with open(certifi_bundle, "rb") as source:
            bundle = bytearray(source.read())
        if bundle and not bundle.endswith(b"\n"):
            bundle.extend(b"\n")

        if sys.platform == "win32" and hasattr(ssl, "enum_certificates"):
            seen = set()
            for store_name in ("ROOT", "CA"):
                try:
                    certificates = ssl.enum_certificates(store_name)
                except OSError:
                    continue
                for certificate, encoding, _trust in certificates:
                    if encoding != "x509_asn" or certificate in seen:
                        continue
                    seen.add(certificate)
                    bundle.extend(ssl.DER_cert_to_PEM_cert(certificate).encode("ascii"))

        with open(bundle_path, "wb") as target:
            target.write(bundle)
        os.environ["REQUESTS_CA_BUNDLE"] = bundle_path
        os.environ["SSL_CERT_FILE"] = bundle_path
        return bundle_path
    except Exception:
        return ""

SSL_CA_BUNDLE = configure_ssl_trust()

def bundled_exe(name):
    exe_name = f"{name}.exe" if os.name == "nt" else name
    candidates = []
    contents_dir = mac_bundle_contents_dir()
    if contents_dir:
        candidates.extend([
            os.path.join(contents_dir, "Frameworks", "bin", exe_name),
            os.path.join(contents_dir, "Resources", "bin", exe_name),
            os.path.join(contents_dir, "MacOS", "bin", exe_name),
        ])
    candidates.extend([
        os.path.join(RESOURCE_DIR, "bin", exe_name),
        os.path.join(BASE_DIR, "bin", exe_name),
        os.path.join(BASE_DIR, "_internal", "bin", exe_name),
        os.path.join(BASE_DIR, exe_name),
        exe_name,
        name,
    ])
    return next((p for p in candidates if os.path.isfile(p)), exe_name)

FFMPEG_EXE = bundled_exe("ffmpeg")
FFPROBE_EXE = bundled_exe("ffprobe")

def ffmpeg_path_hint():
    return (
        f"ffmpeg: {FFMPEG_EXE}\n"
        f"ffprobe: {FFPROBE_EXE}"
    )

def compact_error_text(text, limit=1800):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n..."

def app_cache_dir():
    cache_dir = application_data_dir()
    os.makedirs(cache_dir, exist_ok=True)
    return cache_dir

# ----------------- GLOBALS -----------------
config, custom_links = {}, {}
cancel_flag = False
skip_current_flag = False
current_ffmpeg_process = None
link_widgets = []
input_dirs = []
drive_import_dirs = []
drive_video_metadata = {}
drive_image_downloads = []
drive_rendered_output_dirs = []
rendered_video_metadata = {}
rendered_thumbnail_records = []
internal_unc_links = []
internal_video_links = []
internal_image_links = []
internal_thumbnail_links = []
_dirty = False
_selected_app_set = set()
_app_check_vars = {}
_app_check_widgets = {}
_selection_controls = []
_ui_processing = False
_app_sync_running = False
_last_discovered_apps = {}
_app_sync_after_id = None
local_image_folders_selected = []

# ----------------- LOAD/SAVE -----------------
def load_config():
    global config
    config = load_json(CONFIG_FILE, {})

    # Defaults
    if "input_folders" not in config: config["input_folders"] = []
    if "output_folder" not in config: config["output_folder"] = ""
    if sys.platform == "darwin":
        configured_output = str(config.get("output_folder") or "").strip()
        if not configured_output or re.match(r"^[A-Za-z]:[\\/]", configured_output):
            config["output_folder"] = default_resize_output_root()
        config["input_folders"] = [
            configured_path_for_platform(path)
            for path in config.get("input_folders", [])
        ]
    if "mode" not in config: config["mode"] = "4_sizes"
    if "bg_style" not in config: config["bg_style"] = "color"
    if "color_color" not in config: config["color_color"] = "#FEFBE7"
    if "blur_value" not in config: config["blur_value"] = "30"
    if "move_destination" not in config: config["move_destination"] = ""
    if "user_email" not in config: config["user_email"] = ""
    if "asana_field_gid" not in config: config["asana_field_gid"] = ""
    if "asana_option_gid" not in config: config["asana_option_gid"] = ""
    config["use_asana"] = False
    if "asana_pat_main" not in config: config["asana_pat_main"] = ""
    drive_download_root = str(config.get("drive_download_root", "")).strip()
    if not drive_download_root:
        drive_download_root = os.path.join(BASE_DIR, "drive_downloads")
    elif not os.path.isabs(drive_download_root):
        drive_download_root = os.path.join(BASE_DIR, drive_download_root)
    config["drive_download_root"] = os.path.abspath(drive_download_root)
    if "drive_auto_rename" not in config: config["drive_auto_rename"] = False
    if "local_image_input_folder" not in config: config["local_image_input_folder"] = ""
    config["local_image_input_folder"] = configured_path_for_platform(
        config.get("local_image_input_folder", "")
    )
    configured_image_folders = config.get("local_image_input_folders")
    if not isinstance(configured_image_folders, list):
        configured_image_folders = [config["local_image_input_folder"]]
    config["local_image_input_folders"] = [
        configured_path_for_platform(path)
        for path in configured_image_folders
        if str(path or "").strip()
    ]
    oauth_base_dir = INSTALL_DIR if getattr(sys, "frozen", False) else BASE_DIR
    config["drive_oauth_client_file"] = packaged_file(
        config.get("drive_oauth_client_file"), oauth_base_dir, "oauth_client.json"
    )
    if "app_discovery_root" not in config:
        config["app_discovery_root"] = DEFAULT_APP_DISCOVERY_ROOT
    config["app_discovery_root"] = configured_path_for_platform(
        config.get("app_discovery_root", DEFAULT_APP_DISCOVERY_ROOT)
    )
    if "output_naming_mode" not in config: config["output_naming_mode"] = "OS"
    if "w2w_flow_name" not in config: config["w2w_flow_name"] = ""

def save_config_data(data):
    allowed_keys = {
        "input_folders", "output_folder", "mode", "bg_style", "color_color",
        "blur_value", "move_destination", "selected_apps", "user_email",
        "drive_download_root", "drive_auto_rename", "drive_oauth_client_file",
        "local_image_input_folder", "local_image_input_folders",
        "output_naming_mode", "w2w_flow_name",
        "app_discovery_root",
    }
    clean_data = {key: value for key, value in data.items() if key in allowed_keys}
    data.clear()
    data.update(clean_data)
    save_json_atomic(CONFIG_FILE, data)

def load_custom_links():
    global custom_links
    custom_links = load_json(CUSTOM_LINKS_FILE, {})
    changed = False
    for app_config in custom_links.values():
        if isinstance(app_config, dict) and sys.platform == "darwin":
            for path_key_name in ("folder", "video_folder", "image_folder", "thumbnail_folder"):
                app_config[path_key_name] = configured_path_for_platform(
                    app_config.get(path_key_name, "")
                )
        if not isinstance(app_config, dict) or app_config.get("thumbnail_folder"):
            continue
        thumbnail_folder = thumbnail_folder_from_config(app_config)
        if thumbnail_folder:
            app_config["thumbnail_folder"] = thumbnail_folder
            changed = True
    if changed:
        save_custom_links()

def save_custom_links():
    save_json_atomic(CUSTOM_LINKS_FILE, custom_links)

# ----------------- MISC HELPERS -----------------
def get_video_duration(path):
    try:
        cmd = [
            FFPROBE_EXE, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        if result.returncode != 0:
            err = compact_error_text(result.stderr)
            messagebox.showwarning(
                "FFprobe",
                f"Không đọc được thời lượng video:\n{path}\n\n{err}\n\n{ffmpeg_path_hint()}"
            )
            return 0
        duration = float(result.stdout.strip())
        return int(round(duration))
    except Exception as e:
        messagebox.showwarning(
            "FFprobe",
            f"Không chạy được ffprobe:\n{path}\n\n{e}\n\n{ffmpeg_path_hint()}"
        )
        return 0

def mark_dirty(*_):
    global _dirty
    _dirty = True
    update_summary()

def copy_to_clipboard(s):
    if not pyperclip:
        messagebox.showinfo("Clipboard", s)
        return
    try:
        pyperclip.copy(s)
    except Exception as e:
        messagebox.showwarning("Clipboard", f"Không thể sao chép:\n{e}")

def parse_drop_paths(data: str):
    raw = data.strip()
    paths, buf, in_brace = [], "", False
    for ch in raw:
        if ch == '{': in_brace = True; buf = ""
        elif ch == '}':
            in_brace = False
            if buf: paths.append(buf); buf = ""
        elif ch in ['\n',' '] and not in_brace:
            if buf: paths.append(buf); buf = ""
        else: buf += ch
    if buf: paths.append(buf)
    return [p for p in paths if os.path.isdir(p)]

def set_output_path_from_drop(event):
    paths = parse_drop_paths(event.data)
    if paths:
        output_var.set(paths[0])

def set_local_image_path_from_drop(event):
    paths = parse_drop_paths(event.data)
    if paths:
        set_local_image_folders(paths)

def extract_drive_id(link):
    link = (link or "").strip()
    patterns = [
        (r"/folders/([A-Za-z0-9_-]+)", "folder"),
        (r"/file/d/([A-Za-z0-9_-]+)", "file"),
        (r"[?&]id=([A-Za-z0-9_-]+)", "unknown"),
    ]
    for pattern, kind in patterns:
        m = re.search(pattern, link)
        if m:
            return m.group(1), kind
    if re.fullmatch(r"[A-Za-z0-9_-]{20,}", link):
        return link, "unknown"
    return None, None

def parse_drive_links(raw_text):
    raw_text = (raw_text or "").strip()
    if not raw_text:
        return []
    urls = re.findall(r"https?://[^\s,;\"'<>]+", raw_text)
    candidates = urls[:]
    remainder = raw_text
    for url in urls:
        remainder = remainder.replace(url, " ")
    candidates.extend(re.split(r"[\s,;]+", remainder))

    links = []
    for item in candidates:
        item = item.strip().strip("\"'<>[](){}")
        if not item:
            continue
        if "drive.google.com" in item or re.fullmatch(r"[A-Za-z0-9_-]{20,}", item):
            if item not in links:
                links.append(item)
    return links

def parse_local_folder_paths(raw_text):
    paths = []
    for line in raw_text.splitlines():
        item = line.strip().strip("\"'")
        if not item:
            continue
        if os.path.isdir(item) and item not in paths:
            paths.append(item)
    return paths

def initial_drive_asset_metadata(source_name):
    return initial_asset_metadata(source_name)

def drive_asset_folder_name_from_values(date_code, theme, _label=""):
    return asset_folder_name_from_values(date_code, theme, _label)

def drive_asset_folder_name(metadata):
    return asset_folder_name(metadata)

def current_output_naming_mode():
    if "output_naming_mode_var" in globals():
        return (output_naming_mode_var.get() or "OS").strip().upper()
    return str(config.get("output_naming_mode", "OS")).strip().upper()

def drive_asset_file_name(metadata, size_suffix, duration_sec):
    return asset_file_name(metadata, size_suffix, duration_sec, current_output_naming_mode())

def validate_output_naming_metadata(metadata):
    return validate_asset_naming(metadata, current_output_naming_mode())

def clear_drive_oauth_token():
    clear_oauth_token(app_cache_dir())

def load_drive_oauth_token():
    return load_oauth_token(app_cache_dir())

def make_drive_oauth_session(oauth_client_path, interactive=False):
    return make_oauth_session(
        oauth_client_path,
        app_cache_dir(),
        interactive=interactive,
        ssl_verify=SSL_CA_BUNDLE or True,
        clipboard=pyperclip,
        ui_pump=root.update if "root" in globals() else None,
    )












def drive_api_get(session, url, params=None, stream=False):
    r = session.get(url, params=params or {}, stream=stream, timeout=60)
    if r.status_code == 404:
        raise RuntimeError("Không thấy file/folder Drive hoặc tài khoản Google chưa có quyền truy cập.")
    if r.status_code == 403:
        raise RuntimeError("Tài khoản Google chưa có quyền đọc file/folder Drive hoặc Drive API chưa bật.")
    r.raise_for_status()
    return r

def make_drive_session(interactive_oauth=False):
    configured_path = (
        drive_oauth_client_var.get().strip()
        if "drive_oauth_client_var" in globals()
        else config.get("drive_oauth_client_file", "")
    )
    oauth_base_dir = INSTALL_DIR if getattr(sys, "frozen", False) else BASE_DIR
    oauth_path = packaged_file(configured_path, oauth_base_dir, "oauth_client.json")
    if not os.path.isfile(oauth_path) and sys.platform == "darwin" and getattr(sys, "frozen", False):
        app_bundle = os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))
        external_oauth = os.path.join(os.path.dirname(app_bundle), "oauth_client.json")
        if os.path.isfile(external_oauth):
            oauth_path = external_oauth
    if not os.path.isfile(oauth_path):
        if sys.platform == "darwin":
            raise RuntimeError(
                "Không tìm thấy oauth_client.json. Hãy chọn file OAuth hoặc đặt file cạnh AutoResizeTool.app."
            )
        raise RuntimeError(
            "Không tìm thấy oauth_client.json. Hãy đặt file này cùng thư mục với AutoResizeTool.exe."
        )
    if "drive_oauth_client_var" in globals() and drive_oauth_client_var.get() != oauth_path:
        drive_oauth_client_var.set(oauth_path)
    session, email = make_drive_oauth_session(oauth_path, interactive=interactive_oauth)
    return session, {"mode": "oauth", "email": email, "label": email or "OAuth Google"}

def refresh_drive_auth_status_text():
    if "drive_auth_status_var" not in globals():
        return
    oauth_path = (drive_oauth_client_var.get().strip() if "drive_oauth_client_var" in globals() else "").strip()
    token_data = load_drive_oauth_token()
    if oauth_path and os.path.isfile(oauth_path) and token_data and token_data.get("access_token"):
        try:
            session, email = make_drive_oauth_session(oauth_path, interactive=False)
            label = email or "Google OAuth"
            drive_auth_status_var.set(f"Drive auth: OAuth - {label}")
            return
        except Exception:
            pass
    if oauth_path and os.path.isfile(oauth_path):
        drive_auth_status_var.set("Drive auth: Chưa đăng nhập Google")
    else:
        drive_auth_status_var.set("Drive auth: Chưa có oauth_client.json")

def drive_oauth_login_worker():
    try:
        oauth_path = drive_oauth_client_var.get().strip()
        if not oauth_path:
            raise RuntimeError("Hãy chọn file oauth_client.json trước khi đăng nhập.")
        clear_drive_oauth_token()
        drive_import_status_var.set("?ang m? tr?nh duy?t ?? ??ng nh?p Google...")
        _session, email = make_drive_oauth_session(oauth_path, interactive=True)
        refresh_drive_auth_status_text()
        drive_import_status_var.set(f"Đã đăng nhập Google Drive: {email or 'thành công'}")
        messagebox.showinfo(
            "Google Drive",
            f"Đăng nhập Google thành công.\n{email or ''}".strip(),
        )
    except Exception as e:
        message = str(e).strip() or "Không đăng nhập được Google Drive."
        messagebox.showerror("Google Drive", message)

def drive_oauth_logout():
    try:
        clear_drive_oauth_token()
        refresh_drive_auth_status_text()
        drive_import_status_var.set("Đã đăng xuất Google Drive trên máy này.")
    except Exception as e:
        messagebox.showerror("Google Drive", f"Không đăng xuất được:\n{e}")

def get_drive_file_meta(session, file_id):
    url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
    params = {"fields": "id,name,mimeType,size", "supportsAllDrives": "true"}
    return drive_api_get(session, url, params=params).json()

def list_drive_folder_files(session, folder_id, rel_path="", include_subfolders=False):
    files = []
    page_token = None
    while True:
        query = f"'{folder_id}' in parents and trashed=false"
        params = {
            "q": query,
            "fields": "nextPageToken,files(id,name,mimeType,size)",
            "pageSize": 1000,
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token:
            params["pageToken"] = page_token
        data = drive_api_get(session, "https://www.googleapis.com/drive/v3/files", params=params).json()
        for item in data.get("files", []):
            name = sanitize_filename(item.get("name", "untitled"))
            if item.get("mimeType") == "application/vnd.google-apps.folder":
                if include_subfolders:
                    files.extend(list_drive_folder_files(session, item["id"], os.path.join(rel_path, name), include_subfolders=True))
                continue
            else:
                item["_rel_path"] = rel_path
                files.append(item)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return files

def is_drive_video(meta):
    name = (meta.get("name") or "").lower()
    mime = (meta.get("mimeType") or "").lower()
    return name.endswith(VIDEO_EXTS) or mime.startswith("video/")


def is_drive_image(meta):
    return is_image_asset(meta.get("name", ""), meta.get("mimeType", ""))

def next_unique_path(path):
    return next_available_path(path)


def free_space_for_path(path):
    candidate = os.path.abspath(path)
    while not os.path.exists(candidate):
        parent = os.path.dirname(candidate)
        if parent == candidate:
            break
        candidate = parent
    return shutil.disk_usage(candidate).free


def drive_root_with_capacity(preferred_root, drive_items):
    known_bytes = sum(
        int(item.get("size") or 0)
        for item in drive_items
        if str(item.get("size") or "").isdigit()
    )
    required_free = max(512 * 1024 * 1024, known_bytes + 256 * 1024 * 1024)
    if free_space_for_path(preferred_root) >= required_free:
        return preferred_root

    fallback_root = os.path.join(
        os.environ.get("LOCALAPPDATA", BASE_DIR),
        "AutoResizeTool",
        "drive_downloads",
    )
    if (
        os.path.normcase(os.path.abspath(fallback_root))
        != os.path.normcase(os.path.abspath(preferred_root))
        and free_space_for_path(fallback_root) >= required_free
    ):
        drive_download_root_var.set(fallback_root)
        config["drive_download_root"] = fallback_root
        save_config_data(config)
        drive_import_status_var.set(
            "Ổ lưu cũ đã hết chỗ; tool tự chuyển file tải tạm sang ổ C."
        )
        return fallback_root

    raise RuntimeError(
        "Ổ lưu file tải về không còn đủ dung lượng. "
        "Hãy chọn folder trên ổ C hoặc G tại mục 'Lưu file tải về'."
    )


def resize_root_with_capacity(preferred_root, source_files, output_count):
    source_bytes = sum(
        os.path.getsize(path)
        for path in source_files
        if os.path.isfile(path)
    )
    required_free = max(
        2 * 1024 * 1024 * 1024,
        int(source_bytes * max(output_count, 1) * 1.5),
    )
    if free_space_for_path(preferred_root) >= required_free:
        return preferred_root

    fallback_root = default_resize_output_root()
    if free_space_for_path(fallback_root) < required_free:
        raise RuntimeError(
            "Không còn đủ dung lượng để resize trên cả ổ Output đã chọn và ổ C."
        )

    os.makedirs(fallback_root, exist_ok=True)
    output_var.set(fallback_root)
    config["output_folder"] = fallback_root
    save_config_data(config)
    messagebox.showwarning(
        "Tự đổi thư mục Output",
        f"Ổ chứa Output cũ không đủ dung lượng.\n"
        f"Tool đã tự chuyển Output sang:\n{fallback_root}",
    )
    return fallback_root


def should_skip_input_video_file(dirpath, filename):
    lower_name = filename.lower()
    if not lower_name.endswith(VIDEO_EXTS):
        return True
    if re.search(r"_old_20\d{6}(?:-\d{6})?", lower_name):
        return True

    stem, ext = os.path.splitext(filename)
    dup_match = re.match(r"^(?P<base>.+)_(?P<copy>\d+)$", stem)
    if dup_match:
        original_name = f"{dup_match.group('base')}{ext}"
        if os.path.exists(os.path.join(dirpath, original_name)):
            return True
    return False

def drive_output_name(meta, index):
    original = sanitize_filename(meta.get("name", f"drive_file_{index}"))
    if not drive_auto_rename_var.get():
        return original
    app = sanitize_filename((get_selected_apps() or ["Drive"])[0])
    date = datetime.now().strftime("%Y%m%d")
    stem, ext = os.path.splitext(original)
    return f"{app}_{date}_{index:03d}_{stem}{ext}"

def update_drive_download_progress(file_number, file_count, file_name, downloaded, expected):
    progress_bar.stop()
    progress_bar.config(mode="determinate", maximum=max(expected, 1))
    progress_bar["value"] = min(downloaded, max(expected, 1))
    downloaded_mb = downloaded / (1024 * 1024)
    if expected:
        size_text = f"{downloaded_mb:.1f}/{expected / (1024 * 1024):.1f} MB"
    else:
        size_text = f"{downloaded_mb:.1f} MB"
    progress_status_label.config(
        text=f"Drive: Đang tải {file_number}/{file_count} - {file_name} ({size_text})"
    )


def download_drive_file(
    session,
    file_meta,
    dest_dir,
    index,
    preserve_original_name=False,
    progress_callback=None,
):
    os.makedirs(dest_dir, exist_ok=True)
    filename = (
        sanitize_filename(file_meta.get("name", f"drive_file_{index}"))
        if preserve_original_name
        else drive_output_name(file_meta, index)
    )
    dest_path = next_unique_path(os.path.join(dest_dir, filename))
    base, extension = os.path.splitext(dest_path)
    temp_path = next_unique_path(f"{base}.part{extension}")
    url = f"https://www.googleapis.com/drive/v3/files/{file_meta['id']}?alt=media&supportsAllDrives=true"
    try:
        with drive_api_get(session, url, stream=True) as r, open(temp_path, "wb") as f:
            expected_bytes = int(
                file_meta.get("size")
                or r.headers.get("Content-Length")
                or 0
            )
            downloaded_bytes = 0
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if cancel_flag:
                    raise RuntimeError("Đã hủy tải Drive.")
                if chunk:
                    f.write(chunk)
                    downloaded_bytes += len(chunk)
                    if progress_callback:
                        progress_callback(downloaded_bytes, expected_bytes)
                root.update()
        os.replace(temp_path, dest_path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
    return dest_path

def folder_has_videos(path):
    for dirpath, _, filenames in os.walk(path):
        for filename in filenames:
            if not should_skip_input_video_file(dirpath, filename):
                return True
    return False

def drive_input_dirs_from_download(batch_dir, folder_roots, direct_file_count):
    inputs = []
    for folder_root in folder_roots:
        if not os.path.isdir(folder_root):
            continue
        child_dirs = [
            os.path.join(folder_root, name)
            for name in sorted(os.listdir(folder_root))
            if os.path.isdir(os.path.join(folder_root, name))
        ]
        video_child_dirs = [p for p in child_dirs if folder_has_videos(p)]
        if video_child_dirs:
            inputs.extend(video_child_dirs)
        elif folder_has_videos(folder_root):
            inputs.append(folder_root)
    if direct_file_count and folder_has_videos(batch_dir):
        inputs.append(batch_dir)
    unique = []
    for path in inputs:
        path = os.path.abspath(path)
        if path not in unique:
            unique.append(path)
    return unique

def selected_local_image_folders():
    valid_folders = []
    for configured_folder in local_image_folders_selected:
        expanded = os.path.expandvars(os.path.expanduser(configured_folder))
        absolute_path = os.path.abspath(expanded)
        if os.path.isdir(absolute_path) and absolute_path not in valid_folders:
            valid_folders.append(absolute_path)
    return valid_folders


def refresh_local_image_folder_list(mark_changed=False):
    local_image_folder_listbox.delete(0, tk.END)
    for folder in local_image_folders_selected:
        local_image_folder_listbox.insert(tk.END, folder)
    local_image_input_var.set(
        local_image_folders_selected[0] if local_image_folders_selected else ""
    )
    image_upload_status_var.set(
        f"Đã chọn {len(local_image_folders_selected)} folder Theme; "
        "kéo-thả nhiều folder để thay danh sách."
    )
    if mark_changed:
        mark_dirty()


def set_local_image_folders(paths, append=False):
    normalized = []
    if append:
        normalized.extend(local_image_folders_selected)
    for path in paths:
        absolute_path = os.path.abspath(os.path.expanduser(os.path.expandvars(path)))
        if os.path.isdir(absolute_path) and absolute_path not in normalized:
            normalized.append(absolute_path)
    local_image_folders_selected[:] = normalized
    refresh_local_image_folder_list(True)


def add_local_image_folder_from_dialog():
    selected = filedialog.askdirectory(title="Chọn thêm folder Theme")
    if selected:
        set_local_image_folders([selected], append=True)


def remove_selected_local_image_folders():
    selected_indexes = set(local_image_folder_listbox.curselection())
    if not selected_indexes:
        return
    local_image_folders_selected[:] = [
        folder for index, folder in enumerate(local_image_folders_selected)
        if index not in selected_indexes
    ]
    refresh_local_image_folder_list(True)


def clear_local_image_folders():
    local_image_folders_selected.clear()
    refresh_local_image_folder_list(True)


def refresh_local_image_assets():
    folders = selected_local_image_folders()
    validate_image_source_folders(folders)
    return folders, collect_local_image_assets(folders)


def inspect_selected_local_image_assets():
    folders = selected_local_image_folders()
    validate_image_source_folders(folders)
    image_items, skipped_files = inspect_local_image_assets(folders)
    validate_image_items_for_upload(image_items)
    return folders, image_items, skipped_files


def download_drive_links(run_after=False, ask_after=False):
    global cancel_flag, drive_video_metadata, drive_image_downloads, drive_rendered_output_dirs
    cancel_flag = False
    started_workflow = False
    target_snapshot = capture_selected_app_targets(confirm_upload=True) if run_after else None
    if run_after and target_snapshot is None:
        return
    links = parse_drive_links(drive_links_text.get("1.0", tk.END))
    if not links:
        messagebox.showwarning(
            "Nguồn Drive",
            "Chưa dán link file hoặc folder Google Drive hợp lệ.",
        )
        return

    root_dir = drive_download_root_var.get().strip() or os.path.join(BASE_DIR, "drive_downloads")
    try:
        set_ui_for_processing(True)
        downloaded_videos = []
        drive_video_metadata = {}
        drive_image_downloads = []
        drive_rendered_output_dirs = []

        progress_status_label.config(text="Drive: Đang kết nối tài khoản Google để tải dữ liệu...")
        root.update()
        session, drive_auth_info = make_drive_session(interactive_oauth=True)
        drive_auth_status_var.set(f"Drive auth: OAuth - {drive_auth_info.get('email') or 'Google'}")
        os.makedirs(root_dir, exist_ok=True)

        videos_to_download = []
        images_to_download = []
        for link in links:
            file_id, kind = extract_drive_id(link)
            if not file_id:
                raise RuntimeError(f"Link Drive không hợp lệ: {link}")
            meta = get_drive_file_meta(session, file_id)
            if meta.get("mimeType") == "application/vnd.google-apps.folder" or kind == "folder":
                folder_name = sanitize_filename(meta.get("name", file_id))
                progress_status_label.config(text=f"Drive: Quét video và ảnh trong folder {folder_name}...")
                root.update()
                for item in list_drive_folder_files(
                    session,
                    file_id,
                    folder_name,
                    include_subfolders=True,
                ):
                    if is_drive_video(item):
                        videos_to_download.append(item)
                    elif is_drive_image(item):
                        images_to_download.append(item)
            elif is_drive_video(meta):
                meta["_rel_path"] = ""
                videos_to_download.append(meta)
            elif is_drive_image(meta):
                meta["_rel_path"] = ""
                images_to_download.append(meta)

        if not videos_to_download and not images_to_download:
            raise RuntimeError(
                "Không tìm thấy video hoặc ảnh được hỗ trợ trong link Drive."
            )

        root_dir = drive_root_with_capacity(
            root_dir,
            videos_to_download + images_to_download,
        )
        os.makedirs(root_dir, exist_ok=True)

        total_drive_files = len(videos_to_download) + len(images_to_download)
        for idx, meta in enumerate(videos_to_download, start=1):
            metadata = initial_drive_asset_metadata(meta.get("name", ""))
            dest_dir = os.path.join(root_dir, drive_asset_folder_name(metadata))
            progress_status_label.config(text=f"Drive: Tải video {idx}/{len(videos_to_download)} - {meta.get('name','')}")
            root.update()
            downloaded_path = download_drive_file(
                session,
                meta,
                dest_dir,
                idx,
                progress_callback=lambda downloaded, expected, number=idx, item=meta: update_drive_download_progress(
                    number,
                    total_drive_files,
                    item.get("name", ""),
                    downloaded,
                    expected,
                ),
            )
            downloaded_videos.append(downloaded_path)
            metadata["source_path"] = downloaded_path
            drive_video_metadata[path_key(downloaded_path)] = metadata

        if images_to_download:
            image_batch_dir = next_unique_path(os.path.join(
                root_dir,
                "ImageAds_Drive",
                datetime.now().strftime("%y%m%d_%H%M%S"),
            ))
            os.makedirs(image_batch_dir, exist_ok=True)
            for idx, meta in enumerate(images_to_download, start=1):
                overall_index = len(videos_to_download) + idx
                relative_directory = meta.get("_rel_path", "")
                local_directory = os.path.join(image_batch_dir, relative_directory)
                progress_status_label.config(
                    text=f"Drive: Tải ảnh {idx}/{len(images_to_download)} - {meta.get('name','')}"
                )
                root.update()
                downloaded_path = download_drive_file(
                    session,
                    meta,
                    local_directory,
                    idx,
                    preserve_original_name=True,
                    progress_callback=lambda downloaded, expected, number=overall_index, item=meta: update_drive_download_progress(
                        number,
                        total_drive_files,
                        item.get("name", ""),
                        downloaded,
                        expected,
                    ),
                )
                drive_image_downloads.append(image_asset_item(
                    downloaded_path,
                    meta.get("name", ""),
                    relative_directory,
                ))

        import_dirs = []
        for downloaded_path in downloaded_videos:
            parent_dir = os.path.dirname(os.path.abspath(downloaded_path))
            if parent_dir not in import_dirs:
                import_dirs.append(parent_dir)
        replace_drive_input_paths(import_dirs)
        drive_review_btn.config(state=(tk.NORMAL if drive_video_metadata else tk.DISABLED))

        summary_parts = []
        if downloaded_videos:
            summary_parts.append(f"{len(downloaded_videos)} video")
        if drive_image_downloads:
            summary_parts.append(f"{len(drive_image_downloads)} ảnh Image Ads")
        data_summary = " và ".join(summary_parts)
        if run_after:
            drive_import_status_var.set(f"Đã nhận {data_summary}. Đang xử lý đúng app đã chọn.")
            progress_status_label.config(text=f"Đã nhận {data_summary}, đang chạy tự động.")
            set_ui_for_processing(False)
            started_workflow = True
            if downloaded_videos:
                _main_workflow_worker(target_snapshot)
            else:
                upload_downloaded_drive_images_only(target_snapshot)
            return

        drive_import_status_var.set(f"Đã tải {data_summary}. Sẵn sàng xử lý.")
        progress_status_label.config(text=f"Đã nhận {data_summary}.")
        set_ui_for_processing(False)
        started_workflow = True
    except Exception as e:
        messagebox.showerror("Nguồn dữ liệu", str(e))
    finally:
        if not started_workflow:
            set_ui_for_processing(False)


def open_drive_asset_editor(start_after_save=False):
    records = sorted(
        drive_video_metadata.items(),
        key=lambda item: item[1].get("source_name", "").lower(),
    )
    if not records:
        messagebox.showinfo("Drive", "Chua co video Drive de ra ten.")
        return

    win = tk.Toplevel(root)
    win.title("Ra ten output video Drive")
    win.geometry("1180x560")
    win.minsize(920, 420)
    win.transient(root)
    win.grab_set()

    header = ttk.Frame(win, padding=(16, 14, 16, 8))
    header.pack(fill="x")
    ttk.Label(header, text="Ra ten output video Drive", font=("Segoe UI Semibold", 14)).pack(anchor="w")
    ttk.Label(
        header,
        text="Tool đặt folder theo YYMM/YYMMDD/Theme. Tên video theo kiểu OS, W2W hoặc W2W Outsource đã chọn.",
        foreground="#626b7a",
    ).pack(anchor="w", pady=(4, 0))

    table = ttk.Frame(win, padding=(16, 4, 16, 6))
    table.pack(fill="both", expand=True)
    headings = ["Video nguon", "Theme", "Ma app", "Label", "Ngon ngu", "Date (YYMMDD)", "Folder output"]
    widths = [28, 16, 14, 18, 12, 14, 34]
    for col, (label, width) in enumerate(zip(headings, widths)):
        table.columnconfigure(col, weight=1 if col in (0, 3, 6) else 0)
        ttk.Label(table, text=label, foreground="#626b7a", width=width).grid(
            row=0, column=col, sticky="w", padx=(0, 8), pady=(0, 6))

    canvas = tk.Canvas(table, borderwidth=0, highlightthickness=0, bg="#ffffff")
    scrollbar = ttk.Scrollbar(table, orient="vertical", command=canvas.yview)
    rows = ttk.Frame(canvas)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.grid(row=1, column=0, columnspan=7, sticky="nsew")
    scrollbar.grid(row=1, column=7, sticky="ns")
    table.rowconfigure(1, weight=1)
    canvas_window = canvas.create_window((0, 0), window=rows, anchor="nw")
    rows.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(canvas_window, width=e.width))

    editable_rows = []
    for row_index, (video_key, metadata) in enumerate(records):
        rows.columnconfigure(0, weight=1)
        rows.columnconfigure(3, weight=1)
        rows.columnconfigure(6, weight=1)
        theme_var = tk.StringVar(value=metadata.get("theme", ""))
        app_code_var = tk.StringVar(value=metadata.get("app_code", ""))
        label_var = tk.StringVar(value=metadata.get("label", ""))
        language_var = tk.StringVar(value=metadata.get("language", ""))
        date_var = tk.StringVar(value=metadata.get("date_code", datetime.now().strftime("%y%m%d")))
        preview_var = tk.StringVar()

        ttk.Label(rows, text=metadata.get("source_name", os.path.basename(video_key))).grid(
            row=row_index, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=theme_var, width=18).grid(
            row=row_index, column=1, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=app_code_var, width=14).grid(
            row=row_index, column=2, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=label_var, width=32).grid(
            row=row_index, column=3, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=language_var, width=12).grid(
            row=row_index, column=4, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=date_var, width=12).grid(
            row=row_index, column=5, sticky="ew", padx=(0, 8), pady=4)
        ttk.Label(rows, textvariable=preview_var, foreground="#2563eb").grid(
            row=row_index, column=6, sticky="w", pady=4)
        editable_rows.append({
            "video_key": video_key,
            "theme_var": theme_var,
            "app_code_var": app_code_var,
            "label_var": label_var,
            "language_var": language_var,
            "date_var": date_var,
            "preview_var": preview_var,
        })

    def _normalized_row_values(row):
        return (
            sanitize_filename(row["theme_var"].get().strip()).strip("_ "),
            sanitize_filename(row["app_code_var"].get().strip()).strip("_ "),
            sanitize_filename(row["label_var"].get().strip()).strip("_ "),
            sanitize_filename(row["language_var"].get().strip()).strip("_ ").upper(),
            row["date_var"].get().strip(),
        )

    def refresh_previews(*_):
        for row in editable_rows:
            theme, _app_code, _label, _language, date_code = _normalized_row_values(row)
            row["preview_var"].set(drive_asset_folder_name_from_values(date_code, theme))

    for row in editable_rows:
        for var in (row["theme_var"], row["app_code_var"], row["label_var"], row["language_var"], row["date_var"]):
            var.trace_add("write", refresh_previews)
    refresh_previews()

    actions = ttk.Frame(win, padding=(16, 8, 16, 16))
    actions.pack(fill="x")
    ttk.Label(actions, text="Tên video: OS, W2W hoặc W2WFlow_OS (Outsource) theo lựa chọn hiện tại.", foreground="#626b7a").pack(side="left")

    def save_rows(and_run=False):
        for row in editable_rows:
            theme, app_code, label, language, date_code = _normalized_row_values(row)
            if not theme or not app_code or not label or not language:
                messagebox.showerror("Thieu ten", "Theme, Ma app, Label va Ngon ngu khong duoc de trong.", parent=win)
                return
            if not re.fullmatch(r"\d{6}", date_code):
                messagebox.showerror("Sai ngay", "Date phai theo dang YYMMDD, vi du 260712.", parent=win)
                return
            if not re.fullmatch(r"[A-Za-z]{2,5}", language):
                messagebox.showerror("Sai ngon ngu", "Ngon ngu chi nen la ma ngan, vi du EN hoac ES.", parent=win)
                return

        for row in editable_rows:
            theme, app_code, label, language, date_code = _normalized_row_values(row)
            drive_video_metadata[row["video_key"]].update({
                "theme": theme,
                "app_code": app_code,
                "label": label,
                "language": language,
                "w2w_flow_token": drive_video_metadata[row["video_key"]].get("w2w_flow_token", ""),
                "date_code": date_code,
                "structured_name": True,
            })
        drive_import_status_var.set(f"Da duyet ten {len(editable_rows)} video Drive - san sang render 4 size.")
        win.destroy()
        if and_run:
            _main_workflow_worker()

    ttk.Button(actions, text="Dong", command=win.destroy).pack(side="right", padx=(6, 0))
    ttk.Button(actions, text="Luu ten", command=lambda: save_rows(False)).pack(side="right", padx=(6, 0))
    primary_text = "Xac nhan & chay ngay" if start_after_save else "Luu & Resize / Upload"
    ttk.Button(actions, text=primary_text, style="Primary.TButton",
               command=lambda: save_rows(True)).pack(side="right", padx=(6, 0))

# ----------------- ASANA -----------------
import re as _re
def get_task_gid_from_url(url: str):
    matches = _re.findall(r"/(\d{10,})", url)
    return matches[-1] if matches else None

def _asana_get(pat, url, params=None):
    headers = {"Authorization": f"Bearer {pat}"}
    r = requests.get(url, headers=headers, params=params or {}, timeout=15)
    r.raise_for_status()
    return r.json()["data"]

def search_my_tasks(pat, workspace_gid, search_params):
    url = f"https://app.asana.com/api/1.0/workspaces/{workspace_gid}/tasks/search"
    search_params['opt_fields'] = "name,completed,permalink_url,memberships.project.name"
    return _asana_get(pat, url, params=search_params)

# --- NEW FUNCTION: POST COMMENT INSTEAD OF UPDATE DESCRIPTION ---
def post_task_comment(pat, task_gid, text_to_add):
    """
    Tạo một comment (story) mới trên task thay vì cập nhật description.
    """
    if not all([pat, task_gid, text_to_add]): return True
    
    url = f"https://app.asana.com/api/1.0/tasks/{task_gid}/stories"
    headers = {"Authorization": f"Bearer {pat}"}
    payload = {"data": {"text": text_to_add}}
    
    # Gửi request POST để tạo comment
    r = requests.post(url, headers=headers, json=payload, timeout=15)
    r.raise_for_status()
    return True

def update_task_custom_field(pat, task_gid, field_gid, option_gid):
    if not all([pat, task_gid, field_gid, option_gid]): return True
    url = f"https://app.asana.com/api/1.0/tasks/{task_gid}"
    headers = {"Authorization": f"Bearer {pat}"}
    payload = {"data": {"custom_fields": {field_gid: option_gid}}}
    r = requests.put(url, headers=headers, json=payload, timeout=15)
    r.raise_for_status(); return True

def find_progress_and_done_option(pat, task_gid):
    try:
        task = _asana_get(pat, f"https://app.asana.com/api/1.0/tasks/{task_gid}",
                          params={"opt_fields": "memberships.project.gid"})
        project_gids = sorted({m["project"]["gid"] for m in task.get("memberships", []) if "project" in m})
        candidates = {"progress", "status", "trạng thái"}
        for pg in project_gids:
            settings = _asana_get(
                pat,
                f"https://app.asana.com/api/1.0/projects/{pg}/custom_field_settings",
                params={"opt_fields": "custom_field,custom_field.name,custom_field.gid,custom_field.type,custom_field.enum_options"}
            )
            for s in settings:
                cf = s["custom_field"]
                if cf and cf.get("type") == "enum" and cf.get("name","").strip().lower() in candidates:
                    field_gid = cf["gid"]
                    done_gid = None
                    for opt in (cf.get("enum_options") or []):
                         if opt.get("name","").strip().lower() == "done":
                            done_gid = opt["gid"]; break
                    if done_gid:
                        return field_gid, done_gid
        return None, None
    except requests.exceptions.RequestException as e:
        messagebox.showerror("Asana", f"Không thể tìm GID:\n{e}")
        return None, None






# ----------------- PIPELINE -----------------
PRIMARY_RESIZE_SIZES = [
    ("_916", "1080:1920"),
    ("_11", "1080:1080"),
    ("_169", "1920:1080"),
    ("_45", "1080:1350"),
]

def sizes_for_mode(_mode):
    return PRIMARY_RESIZE_SIZES[:]

def get_selected_apps():
    return sorted(_selected_app_set)


def capture_selected_app_targets(confirm_upload=False):
    try:
        selected_apps, app_targets = build_app_target_snapshot(
            custom_links,
            get_selected_apps(),
        )
    except ValueError as exc:
        messagebox.showerror("Ứng dụng", str(exc))
        return None
    if confirm_upload:
        target_lines = []
        for tag in selected_apps:
            app_cfg = app_targets[tag]
            video_root = (app_cfg.get("video_folder") or app_cfg.get("folder") or "").strip()
            image_root = image_folder_from_config(app_cfg)
            dated_image_root = dated_upload_root(image_root) if image_root else ""
            thumbnail_root = thumbnail_folder_from_config(app_cfg)
            target_lines.append(
                f"• {tag}\n"
                f"  Video: {video_root or '(chưa cấu hình)'}\n"
                f"  Image Ads hôm nay: {dated_image_root or '(chưa cấu hình)'}\n"
                f"  Thumbnail: {thumbnail_root or '(chưa cấu hình)'}"
            )
        confirmed = messagebox.askyesno(
            "Xác nhận đúng app upload",
            "Tool sẽ khóa app đích sau đây cho toàn bộ lượt chạy:\n\n"
            + "\n\n".join(target_lines)
            + "\n\nTiếp tục?",
        )
        if not confirmed:
            return None
    return selected_apps, app_targets


def set_ui_for_processing(is_processing):
    global _ui_processing
    _ui_processing = is_processing
    state = tk.DISABLED if is_processing else tk.NORMAL
    cancel_state = tk.NORMAL if is_processing else tk.DISABLED
    for btn in [
        process_btn, save_btn, paste_inputs_btn, suggest_out_btn,
        copy_all_unc_btn, drive_download_btn, drive_download_run_btn,
        upload_image_btn, local_image_browse_btn,
        local_image_remove_btn, local_image_clear_btn,
    ]:
        btn.config(state=state)
    local_image_folder_listbox.config(state=state)
    for control in _selection_controls:
        control.config(state=state)
    for checkbox in _app_check_widgets.values():
        checkbox.config(state=state)
    drive_review_btn.config(state=(tk.DISABLED if is_processing or not drive_video_metadata else tk.NORMAL))
    cancel_btn.config(state=cancel_state)
    skip_btn.config(state=cancel_state)
    if is_processing:
        progress_bar.stop()
        progress_bar.config(mode="indeterminate", maximum=100)
        progress_bar.start(10)
    else:
        progress_bar.stop()
        progress_bar["value"] = 0


def skip_current(set_flag=True):
    global skip_current_flag
    skip_current_flag = set_flag

def clear_link_widgets():
    global link_widgets
    for w in link_widgets: w.destroy()
    link_widgets = []

def _pick_output_subfolders(output_root, topnames):
    picked = []
    for tn in topnames:
        p = os.path.join(output_root, tn)
        if os.path.isdir(p): picked.append(p)
    return picked

def _current_output_subfolders(output_root):
    drive_inputs = {path_key(p) for p in drive_import_dirs}
    normal_topnames = [
        os.path.basename(p.rstrip("/\\"))
        for p in input_dirs
        if os.path.isdir(p) and path_key(p) not in drive_inputs
    ]
    picked = _pick_output_subfolders(output_root, normal_topnames)
    drive_candidates = drive_rendered_output_dirs[:] + [
        os.path.join(output_root, drive_asset_folder_name(metadata))
        for metadata in drive_video_metadata.values()
    ]
    for path in drive_candidates:
        if os.path.isdir(path) and path not in picked:
            picked.append(path)
    return picked

def _theme_folders_ready_for_upload(output_root, folders, minimum_videos=5):
    return folders_ready_for_upload(
        output_root,
        folders,
        rendered_video_metadata.values(),
        minimum_videos,
    )


def create_video_thumbnail(video_path, output_root):
    """Extract the first rendered frame using the final video filename."""
    thumbnail_dir = os.path.join(output_root, ".thumbnails")
    os.makedirs(thumbnail_dir, exist_ok=True)
    video_stem = os.path.splitext(os.path.basename(video_path))[0]
    thumbnail_path = next_unique_path(os.path.join(thumbnail_dir, f"{video_stem}.jpg"))
    return extract_video_thumbnail(
        video_path,
        thumbnail_path,
        FFMPEG_EXE,
        creationflags=CREATE_NO_WINDOW,
    )


def thumbnail_files_for_output_folders(output_folders):
    selected = []
    normalized_folders = [os.path.abspath(folder) for folder in output_folders]
    for record in rendered_thumbnail_records:
        video_path = os.path.abspath(record.get("video_path", ""))
        for folder in normalized_folders:
            try:
                if os.path.commonpath([video_path, folder]) == folder:
                    selected.append(record["thumbnail_path"])
                    break
            except ValueError:
                continue
    return selected



def process_videos_func():
    global cancel_flag, skip_current_flag, current_ffmpeg_process
    global drive_rendered_output_dirs, rendered_video_metadata, rendered_thumbnail_records
    rendered_video_metadata = {}
    rendered_thumbnail_records = []
    output_folder = output_var.get()
    mode = mode_var.get()
    roots = input_dirs[:] if input_dirs else []
    if not roots and not drive_video_metadata and drive_image_downloads:
        drive_rendered_output_dirs = []
        return True
    if not roots and not drive_video_metadata:
        local_drive_paths = [
            path for path in parse_local_folder_paths(drive_links_text.get("1.0", tk.END))
            if folder_has_videos(path)
        ]
        if local_drive_paths:
            roots = local_drive_paths
    if not roots and not drive_video_metadata and output_folder and os.path.isdir(output_folder) and folder_has_videos(output_folder):
        roots = [output_folder]
    if not roots and not drive_video_metadata:
        messagebox.showerror("Lỗi", "Chưa chọn thư mục Input!")
        return False
    if not output_folder:
        messagebox.showerror("Lỗi", "Chưa chọn Output!")
        return False
    try:
        os.makedirs(output_folder, exist_ok=True)
    except Exception as e:
        messagebox.showerror("Tạo Output", f"Không thể tạo:\n{output_folder}\n{e}")
        return False

    files, file_roots = [], []
    if drive_video_metadata:
        drive_roots = [os.path.abspath(p) for p in drive_import_dirs if os.path.isdir(p)]
        for video_key, metadata in drive_video_metadata.items():
            source_path = os.path.abspath(metadata.get("source_path", video_key))
            if not os.path.isfile(source_path):
                continue
            matched_root = None
            for root_dir in drive_roots:
                try:
                    if os.path.commonpath([source_path, root_dir]) == root_dir:
                        matched_root = root_dir
                        break
                except ValueError:
                    pass
            files.append(source_path)
            file_roots.append(matched_root or os.path.dirname(source_path))
    else:
        for root_dir in roots:
            if not os.path.isdir(root_dir):
                continue
            for dirpath, _, filenames in os.walk(root_dir):
                for filename in filenames:
                    if not should_skip_input_video_file(dirpath, filename):
                        files.append(os.path.join(dirpath, filename))
                        file_roots.append(root_dir)

    if not files:
        messagebox.showinfo("Thông báo", "Không có video trong các thư mục Input.")
        return False

    qual_preset, qual_crf = "ultrafast", "23"
    bg = bg_option_var.get()
    standard_sizes = sizes_for_mode(mode)
    output_folder = resize_root_with_capacity(
        output_folder,
        files,
        len(standard_sizes),
    )
    ops = sum(len(standard_sizes) for _path in files)
    done = 0
    drive_rendered_output_dirs = []

    for idx, path in enumerate(files):
        if cancel_flag:
            break

        duration_sec = get_video_duration(path)
        dur_suffix = f"_{duration_sec}s" if duration_sec > 0 else ""

        base = os.path.splitext(os.path.basename(path))[0]
        this_root = file_roots[idx]
        rel_in_root = os.path.relpath(path, this_root)
        top_name = os.path.basename(this_root.rstrip("/\\"))
        rel_dir = os.path.dirname(rel_in_root)
        drive_metadata = drive_video_metadata.get(path_key(path))
        local_metadata = infer_structured_asset_metadata(path) if not drive_metadata else None
        active_metadata = drive_metadata or local_metadata
        if active_metadata:
            active_metadata["source_path"] = path
            rendered_video_metadata[path_key(path)] = active_metadata

        if active_metadata and duration_sec <= 0:
            messagebox.showerror("Drive", f"Không đọc được số giây video:\n{active_metadata.get('source_name', base)}")
            return False

        if active_metadata and (
            not active_metadata.get("theme")
            or not active_metadata.get("app_code")
            or not active_metadata.get("label")
            or not active_metadata.get("language")
        ):
            messagebox.showerror("Drive", f"Video chua du Theme / App / Label / Ngon ngu:\n{active_metadata.get('source_name', base)}")
            return False
        naming_error = validate_output_naming_metadata(active_metadata) if active_metadata else ""
        if naming_error:
            messagebox.showerror("Dat ten output", naming_error)
            return False

        skip_this_file = False
        for suf, dims in standard_sizes:
            if cancel_flag:
                break
            if skip_current_flag:
                progress_status_label.config(text=f"Bo qua: {base}{suf}")
                root.update()
                skip_current(False)
                skip_this_file = True
                break

            done += 1
            w, h = dims.split(":")
            if active_metadata:
                final_output_dir = os.path.join(output_folder, drive_asset_folder_name(active_metadata))
                out_filename = drive_asset_file_name(active_metadata, suf, duration_sec)
                if final_output_dir not in drive_rendered_output_dirs:
                    drive_rendered_output_dirs.append(final_output_dir)
            else:
                final_output_dir = os.path.join(output_folder, top_name, rel_dir)
                out_filename = f"{base}{suf}{dur_suffix}.mp4"

            os.makedirs(final_output_dir, exist_ok=True)
            out = next_unique_path(os.path.join(final_output_dir, out_filename))
            output_base, output_extension = os.path.splitext(out)
            temp_out = next_unique_path(f"{output_base}.part{output_extension}")
            progress_name = os.path.splitext(out_filename)[0]
            progress_status_label.config(text=f"Resize {progress_name} ({done}/{ops})")

            cmd = [FFMPEG_EXE, "-y", "-hide_banner", "-loglevel", "error", "-i", path]
            v = ["-c:v", "libx264", "-preset", qual_preset, "-crf", qual_crf, "-pix_fmt", "yuv420p"]
            a = ["-c:a", "aac", "-ar", "44100", "-b:a", "128k"]

            if bg == "color":
                color = color_value.get()
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={color},setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", temp_out]
            elif bg == "blur":
                blur = blur_value.get()
                fc = (
                    f"[0:v]split=2[fg][bg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
                    f"crop={w}:{h},gblur=sigma={blur}[b];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[f];"
                    f"[b][f]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
                )
                cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?", *v, *a, temp_out]
            elif bg == "scale_fill":
                vf = f"scale={w}:-1,crop={w}:{h},setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", temp_out]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", temp_out]

            try:
                was_skipped = False
                current_ffmpeg_process = subprocess.Popen(
                    cmd,
                    creationflags=CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                while current_ffmpeg_process.poll() is None:
                    if cancel_flag:
                        current_ffmpeg_process.terminate()
                        current_ffmpeg_process.wait()
                        break
                    if skip_current_flag:
                        current_ffmpeg_process.terminate()
                        current_ffmpeg_process.wait()
                        was_skipped = True
                        skip_this_file = True
                        progress_status_label.config(text=f"Bo qua: {base}{suf}")
                        root.update()
                        skip_current(False)
                        break
                    root.update()
                    time.sleep(0.1)

                if cancel_flag or was_skipped:
                    if os.path.exists(temp_out):
                        os.remove(temp_out)
                    if was_skipped:
                        break
                    continue

                if current_ffmpeg_process.returncode != 0:
                    _, stderr = current_ffmpeg_process.communicate()
                    err = compact_error_text(stderr.decode("utf-8", "ignore"))
                    if os.path.exists(temp_out):
                        os.remove(temp_out)
                    messagebox.showerror(
                        "FFmpeg",
                        "Không thể resize video.\n\n"
                        f"Input:\n{path}\n\n"
                        f"Output:\n{out}\n\n"
                        f"Lỗi ffmpeg:\n{err or '(không có stderr)'}\n\n"
                        f"{ffmpeg_path_hint()}"
                    )
                    return False
                os.replace(temp_out, out)
                progress_status_label.config(text=f"Tạo thumbnail: {progress_name}")
                root.update()
                thumbnail_path = create_video_thumbnail(out, output_folder)
                rendered_thumbnail_records.append({
                    "video_path": out,
                    "thumbnail_path": thumbnail_path,
                })

            except Exception as e:
                if os.path.exists(temp_out):
                    try:
                        os.remove(temp_out)
                    except OSError:
                        pass
                messagebox.showerror(
                    "FFmpeg",
                    "Không thể hoàn tất resize hoặc tạo thumbnail.\n\n"
                    f"Input:\n{path}\n\n"
                    f"Output:\n{out}\n\n"
                    f"Lỗi:\n{e}\n\n"
                    f"{ffmpeg_path_hint()}"
                )
                return False
        if skip_this_file:
            continue
    return not cancel_flag

def _display_link_results():
    clear_link_widgets()
    groups = (
        ("Drive local - Video", internal_video_links),
        ("Drive local - Thumbnail", internal_thumbnail_links),
        ("Drive local - Image", internal_image_links),
    )
    row_index = 0
    for group_name, paths in groups:
        if not paths:
            continue
        local_group = ttk.LabelFrame(results_canvas_frame, text=group_name)
        local_group.grid(row=row_index, column=0, sticky="ew", pady=4)
        row_index += 1
        link_widgets.append(local_group)
        for local_path in paths:
            row = ttk.Frame(local_group)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text=os.path.basename(local_path) + ":").pack(side="left")
            ent = ttk.Entry(row)
            ent.insert(0, local_path)
            ent.config(state="readonly")
            ent.pack(side="left", fill="x", expand=True, padx=6)
            ttk.Button(row, text="Copy", command=lambda l=local_path: copy_to_clipboard(l)).pack(side="left")


def copy_image_items_to_apps(
    image_items,
    selected_apps,
    progress_prefix="Upload ảnh",
    app_targets=None,
):
    validate_image_items_for_upload(image_items)
    errors = []
    copied_file_count = 0
    upload_timestamp = datetime.now()
    for app_idx, tag in enumerate(selected_apps, start=1):
        if cancel_flag:
            break
        app_cfg = (app_targets or custom_links).get(tag, {})
        image_dest_root = image_folder_from_config(app_cfg)
        progress_status_label.config(
            text=f"{progress_prefix} [{app_idx}/{len(selected_apps)}] {tag}..."
        )
        root.update()
        if not image_dest_root:
            errors.append(f"{tag}: chưa có đường dẫn Drive local Image")
            continue
        try:
            dated_image_root = dated_upload_root(image_dest_root, upload_timestamp)
            copied_image_dirs, copied_images = copy_image_assets(
                image_items,
                dated_image_root,
            )
            copied_file_count += len(copied_images)
            for destination_dir in copied_image_dirs:
                if destination_dir not in internal_image_links:
                    internal_image_links.append(destination_dir)
        except Exception as exc:
            errors.append(f"{tag}: {exc}")
    return copied_file_count, errors


def confirm_local_image_upload(folders, image_items, skipped_files, selected_apps, app_targets):
    missing_destinations = [
        tag
        for tag in selected_apps
        if not str(app_targets[tag].get("image_folder") or "").strip()
    ]
    if missing_destinations:
        raise RuntimeError(
            "Các app chưa có đường dẫn Drive local Image:\n- "
            + "\n- ".join(missing_destinations)
        )

    source_lines = [f"• {folder}" for folder in folders]
    destination_lines = []
    for tag in selected_apps[:12]:
        image_root = str(app_targets[tag].get("image_folder") or "").strip()
        destination_lines.append(f"• {tag}: {dated_upload_root(image_root)}")
    if len(selected_apps) > 12:
        destination_lines.append(f"• ... và {len(selected_apps) - 12} app khác")

    return messagebox.askyesno(
        "Xác nhận upload ảnh",
        "Nguồn:\n"
        + "\n".join(source_lines)
        + f"\n\nẢnh hợp lệ: {len(image_items)}"
        + f"\nFile bỏ qua: {len(skipped_files)}"
        + "\nĐịnh dạng: JPG, JPEG, PNG, WEBP"
        + "\n\nĐích upload:\n"
        + "\n".join(destination_lines)
        + "\n\nTool giữ nguyên tên và folder con, không resize. "
          "File trùng tên sẽ được thêm _2, _3. Tiếp tục?",
    )


def record_image_upload(
    folders,
    selected_apps,
    app_targets,
    valid_count,
    skipped_count,
    copied_count,
    errors,
):
    try:
        append_json_line(
            os.path.join(app_cache_dir(), "image_upload_history.jsonl"),
            {
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "source_folders": list(folders),
                "apps": list(selected_apps),
                "destinations": {
                    tag: dated_upload_root(
                        str(app_targets[tag].get("image_folder") or "").strip()
                    )
                    for tag in selected_apps
                },
                "valid_images": valid_count,
                "skipped_files": skipped_count,
                "copied_images": copied_count,
                "errors": list(errors),
                "status": "completed" if not errors else "partial",
            },
        )
    except OSError:
        pass


def upload_downloaded_drive_images_only(target_snapshot=None):
    global internal_unc_links, internal_video_links, internal_image_links
    global internal_thumbnail_links, cancel_flag, drive_image_downloads
    cancel_flag = False
    internal_unc_links = []
    internal_video_links = []
    internal_image_links = []
    internal_thumbnail_links = []
    clear_link_widgets()
    set_ui_for_processing(True)
    try:
        image_items = list(drive_image_downloads)
        if not image_items:
            raise RuntimeError("Link Drive không có ảnh Image Ads để upload.")
        target_snapshot = target_snapshot or capture_selected_app_targets(confirm_upload=True)
        if target_snapshot is None:
            return
        selected_apps, app_targets = target_snapshot

        copied_file_count, errors = copy_image_items_to_apps(
            image_items,
            selected_apps,
            "Upload ảnh Drive",
            app_targets,
        )
        internal_unc_links = list(internal_image_links)
        _display_link_results()
        if cancel_flag:
            progress_status_label.config(text="Đã hủy khi đang upload ảnh Drive.")
            messagebox.showwarning("Đã hủy", "Quá trình upload ảnh Drive đã bị hủy.")
        elif errors:
            progress_status_label.config(text="Upload ảnh Drive hoàn tất nhưng có app bị lỗi.")
            messagebox.showwarning(
                "Upload ảnh Drive",
                f"Đã chép {copied_file_count} ảnh.\n\n"
                "Các app chưa hoàn tất:\n- " + "\n- ".join(errors),
            )
        else:
            progress_status_label.config(text="Upload ảnh Drive hoàn tất!")
            messagebox.showinfo(
                "Upload ảnh Drive thành công",
                f"Đã chép {len(image_items)} ảnh vào {len(selected_apps)} app, "
                "đúng thư mục YYMM/YYMMDD.",
            )
        drive_import_status_var.set(
            f"Đã upload {len(image_items)} ảnh Drive vào đúng app đã chọn."
        )
        drive_image_downloads = []
    except Exception as exc:
        progress_status_label.config(text="Upload ảnh Drive chưa thực hiện.")
        messagebox.showerror("Upload ảnh Drive", str(exc))
    finally:
        set_ui_for_processing(False)


def upload_local_images_only():
    global internal_unc_links, internal_video_links, internal_image_links
    global internal_thumbnail_links, cancel_flag
    cancel_flag = False
    internal_unc_links = []
    internal_video_links = []
    internal_image_links = []
    internal_thumbnail_links = []
    clear_link_widgets()
    set_ui_for_processing(True)
    local_image_folders = []
    image_items = []
    skipped_files = []
    selected_apps = ()
    app_targets = {}
    copied_file_count = 0
    history_recorded = False
    try:
        target_snapshot = capture_selected_app_targets(confirm_upload=False)
        if target_snapshot is None:
            return
        selected_apps, app_targets = target_snapshot
        local_image_folders, image_items, skipped_files = inspect_selected_local_image_assets()
        if not local_image_folders:
            raise RuntimeError(
                "Chưa chọn folder ảnh local hợp lệ.\n"
                "Bấm 'Chọn folder...' rồi chọn folder cần upload."
            )
        if not image_items:
            raise RuntimeError(
                "Folder đã chọn không có file ảnh được hỗ trợ.\n"
                "Định dạng: PNG, JPG, JPEG, WEBP."
            )
        if not confirm_local_image_upload(
            local_image_folders,
            image_items,
            skipped_files,
            selected_apps,
            app_targets,
        ):
            progress_status_label.config(text="Đã hủy upload ảnh.")
            return

        copied_file_count, errors = copy_image_items_to_apps(
            image_items,
            selected_apps,
            app_targets=app_targets,
        )
        record_image_upload(
            local_image_folders,
            selected_apps,
            app_targets,
            len(image_items),
            len(skipped_files),
            copied_file_count,
            errors,
        )
        history_recorded = True

        internal_unc_links = list(internal_image_links)
        _display_link_results()
        if errors:
            progress_status_label.config(text="Upload ảnh hoàn tất nhưng có app bị lỗi.")
            messagebox.showwarning(
                "Upload ảnh",
                f"Đã chép {copied_file_count} ảnh.\n\n"
                "Các app chưa hoàn tất:\n- " + "\n- ".join(errors),
            )
        else:
            progress_status_label.config(text="Upload ảnh hoàn tất!")
            messagebox.showinfo(
                "Upload ảnh thành công",
                f"Đã chép {len(local_image_folders)} folder Theme với {len(image_items)} ảnh "
                f"vào {len(selected_apps)} app.\n"
                f"Đã bỏ qua {len(skipped_files)} file không đúng định dạng.",
            )
        image_upload_status_var.set(
            f"Đã upload {len(local_image_folders)} folder Theme, {len(image_items)} ảnh."
        )
    except Exception as exc:
        if local_image_folders and selected_apps and not history_recorded:
            record_image_upload(
                local_image_folders,
                selected_apps,
                app_targets,
                len(image_items),
                len(skipped_files),
                copied_file_count,
                [str(exc)],
            )
        progress_status_label.config(text="Upload ảnh chưa thực hiện.")
        image_upload_status_var.set("Upload ảnh chưa thực hiện; kiểm tra lại folder và app đích.")
        messagebox.showerror("Upload ảnh", str(exc))
    finally:
        set_ui_for_processing(False)


def _main_workflow_worker(target_snapshot=None):
    global internal_unc_links, internal_video_links, internal_image_links
    global internal_thumbnail_links, cancel_flag, drive_image_downloads
    cancel_flag = False
    internal_unc_links = []
    internal_video_links = []
    internal_image_links = []
    internal_thumbnail_links = []
    pending_drive_images = list(drive_image_downloads)
    clear_link_widgets()
    set_ui_for_processing(True)
    try:
        target_snapshot = target_snapshot or capture_selected_app_targets(confirm_upload=True)
        if target_snapshot is None:
            return
        selected_apps, app_targets = target_snapshot
        progress_status_label.config(
            text="Đã khóa app đích: " + ", ".join(selected_apps)
        )
        root.update()
        progress_status_label.config(text="Đang resize video...")
        if not process_videos_func():
            if cancel_flag:
                progress_status_label.config(text="Đã hủy!")
                messagebox.showwarning("Đã hủy", "Quá trình đã bị hủy.")
            return

        src_folder = output_var.get()
        subfolders_to_copy, skipped_theme_uploads = _theme_folders_ready_for_upload(
            src_folder, _current_output_subfolders(src_folder)
        )
        if not subfolders_to_copy and not skipped_theme_uploads:
            messagebox.showerror(
                "Drive local - Video",
                "Không tìm thấy folder output vừa render để chép sang ứng dụng.",
            )
            progress_status_label.config(text="Không tìm thấy output để upload.")
            return

        thumbnail_files = thumbnail_files_for_output_folders(subfolders_to_copy)
        copy_errors = []
        for app_idx, tag in enumerate(selected_apps):
            if cancel_flag:
                break
            app_cfg = app_targets.get(tag, {})
            video_dest_root = (app_cfg.get("video_folder") or app_cfg.get("folder") or "").strip()
            thumbnail_dest_root = thumbnail_folder_from_config(app_cfg)

            progress_status_label.config(
                text=f"Ứng dụng [{app_idx+1}/{len(selected_apps)}] {tag}: Đang chép video và thumbnail..."
            )
            root.update()
            if not video_dest_root:
                copy_errors.append(f"{tag}: chưa có đường dẫn Drive local Video")
            else:
                try:
                    for source_path in subfolders_to_copy:
                        rel_path = os.path.relpath(source_path, src_folder)
                        destination_path = os.path.join(video_dest_root, rel_path)
                        os.makedirs(os.path.dirname(destination_path), exist_ok=True)
                        shutil.copytree(source_path, destination_path, dirs_exist_ok=True)
                        if destination_path not in internal_video_links:
                            internal_video_links.append(destination_path)
                except Exception as exc:
                    copy_errors.append(f"{tag} - Video: {exc}")

            if thumbnail_files and not thumbnail_dest_root:
                copy_errors.append(f"{tag}: chưa có đường dẫn Drive local Thumbnail")
            elif thumbnail_files:
                try:
                    copied_thumbnails = copy_files_flat(
                        thumbnail_files,
                        thumbnail_dest_root,
                    )
                    if copied_thumbnails and thumbnail_dest_root not in internal_thumbnail_links:
                        internal_thumbnail_links.append(thumbnail_dest_root)
                except Exception as exc:
                    copy_errors.append(f"{tag} - Thumbnail: {exc}")

        copied_drive_image_count = 0
        if pending_drive_images and not cancel_flag:
            copied_drive_image_count, image_copy_errors = copy_image_items_to_apps(
                pending_drive_images,
                selected_apps,
                "Upload ảnh Drive",
                app_targets,
            )
            copy_errors.extend(image_copy_errors)
            drive_image_downloads = []

        internal_unc_links = list(dict.fromkeys(
            internal_video_links + internal_thumbnail_links + internal_image_links
        ))
        _display_link_results()

        if cancel_flag:
            progress_status_label.config(text="Đã hủy khi đang chép video.")
            messagebox.showwarning("Đã hủy", "Quá trình chép video đã bị hủy.")
            return

        detail_sections = []
        if copy_errors:
            detail_sections.append("Các app chưa hoàn tất:\n- " + "\n- ".join(copy_errors))
        if skipped_theme_uploads:
            skipped_names = "\n".join(
                f"- {os.path.basename(folder)}: {count}/5 video"
                for folder, count in skipped_theme_uploads
            )
            detail_sections.append(
                "Các theme dưới 5 video chưa được chép lên Drive local:\n" + skipped_names
            )

        if detail_sections:
            progress_status_label.config(text="Hoàn tất nhưng có mục chưa được chép.")
            messagebox.showwarning("Hoàn tất có cảnh báo", "\n\n".join(detail_sections))
        else:
            progress_status_label.config(text="Hoàn tất!")
            messagebox.showinfo(
                "Thành công",
                f"Đã resize, tạo {len(thumbnail_files)} thumbnail"
                + (
                    f", upload {copied_drive_image_count} ảnh Image Ads"
                    if pending_drive_images
                    else ""
                )
                + " và chép vào đúng app đã chọn.",
            )
    except Exception as exc:
        progress_status_label.config(text="Quy trình video bị lỗi.")
        messagebox.showerror("Quy trình video", str(exc))
    finally:
        set_ui_for_processing(False)



# ----------------- TEST BUTTONS -----------------
def test_asana():
    pat = main_asana_pat_var.get().strip()
    if not pat: messagebox.showwarning("Asana", "Chưa nhập PAT."); return
    try:
        _ = _asana_get(pat, "https://app.asana.com/api/1.0/workspaces")
        messagebox.showinfo("Asana", "PAT hợp lệ • Kết nối OK")
    except Exception as e:
        messagebox.showerror("Asana", f"Kết nối thất bại:\n{e}")


def test_unc():
    tag = move_custom_link_var.get()
    rootp = (custom_links.get(tag) or {}).get("folder","").strip()
    if not rootp: messagebox.showwarning("UNC","App chưa có UNC folder"); return
    try:
        os.makedirs(rootp, exist_ok=True)
        testfile = os.path.join(rootp, ".permcheck.tmp")
        with open(testfile, "w", encoding="utf-8") as f: f.write("ok")
        os.remove(testfile)
        messagebox.showinfo("UNC","Quyền ghi/đọc OK")
    except Exception as e:
        messagebox.showerror("UNC", f"Không ghi/đọc được:\n{e}")

# ----------------- CHANNEL MANAGER (POPUP) -----------------

def open_task_selector_popup():
    pat = main_asana_pat_var.get().strip()
    if not pat:
        messagebox.showwarning("Thiếu PAT", "Vui lòng nhập Asana PAT.")
        return

    win = tk.Toplevel(root)
    win.title("Chọn Task từ Asana (Giữ Ctrl/Shift để chọn nhiều)")
    win.geometry("550x400")
    win.transient(root)
    win.grab_set()

    list_frame = ttk.Frame(win, padding=10)
    list_frame.pack(fill="both", expand=True)
    list_frame.rowconfigure(1, weight=1)
    list_frame.columnconfigure(0, weight=1)

    status_label = ttk.Label(list_frame, text="Đang tải danh sách task...")
    status_label.grid(row=0, column=0, sticky="ew", pady=(0, 5))

    scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL)
    task_listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, font=("Segoe UI", 10), selectmode=tk.EXTENDED)
    scrollbar.config(command=task_listbox.yview)

    task_listbox.grid(row=1, column=0, sticky="nsew")
    scrollbar.grid(row=1, column=1, sticky="ns")

    task_data_map = {}

    def _fetch_and_populate_tasks():
        status_label.config(text="Đang tìm kiếm...")
        task_listbox.delete(0, tk.END)
        root.update_idletasks()
        try:
            workspaces = _asana_get(pat, "https://app.asana.com/api/1.0/workspaces")
            if not workspaces:
                status_label.config(text="Lỗi: Không tìm thấy workspace.")
                return
            workspace_gid = workspaces[0]["gid"]

            date_since = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
            params = {
                "assignee.any": "me",
                "created_on.after": date_since,
                "completed": "false",
                "sort_by": "created_at",
            }

            status_label.config(text="Đang tải task (tạo trong 7 ngày, chưa xong)...")
            tasks = search_my_tasks(pat, workspace_gid, params)

            if not tasks:
                status_label.config(text="Không tìm thấy task nào phù hợp.")
                return

            for task in tasks:
                project_name = "No Project"
                memberships = task.get("memberships", [])
                if memberships and memberships[0].get("project"):
                    project_name = memberships[0]["project"].get("name", "No Project")
                
                display_text = f"[{project_name}] {task.get('name', 'Untitled')}"
                task_listbox.insert(tk.END, display_text)
                task_data_map[display_text] = task
                
            status_label.config(text=f"Tìm thấy {len(tasks)} task. Vui lòng chọn:")

        except requests.exceptions.RequestException as e:
            status_label.config(text="Lỗi API Asana!")
            messagebox.showerror("Lỗi Asana", f"Không thể lấy danh sách task:\n{e}", parent=win)
        except Exception as e:
            status_label.config(text="Đã xảy ra lỗi không xác định!")
            messagebox.showerror("Lỗi", f"Đã xảy ra lỗi:\n{e}", parent=win)

    def on_select():
        selected_indices = task_listbox.curselection()
        if not selected_indices:
            messagebox.showwarning("Chưa chọn", "Vui lòng chọn ít nhất một task từ danh sách.", parent=win)
            return
        
        new_urls = []
        for index in selected_indices:
            selected_text = task_listbox.get(index)
            selected_task_data = task_data_map.get(selected_text)
            if selected_task_data and selected_task_data.get("permalink_url"):
                new_urls.append(selected_task_data["permalink_url"])

        if new_urls:
            current_text = task_urls_text.get("1.0", tk.END).strip()
            final_text = "\n".join(new_urls)
            if current_text:
                task_urls_text.insert(tk.END, f"\n{final_text}")
            else:
                task_urls_text.insert("1.0", final_text)
        
        win.destroy()
            
    def on_double_click(event):
        on_select()

    task_listbox.bind("<Double-1>", on_double_click)

    btn_frame = ttk.Frame(win, padding=10)
    btn_frame.pack(fill="x")
    ttk.Button(btn_frame, text="Chọn", command=on_select).pack(side="right", padx=5)
    ttk.Button(btn_frame, text="Hủy", command=win.destroy).pack(side="right")
    
    _fetch_and_populate_tasks()

def inspect_task_fields_popup():
    pat = main_asana_pat_var.get().strip()
    first_url = task_urls_text.get("1.0", "1.0 lineend").strip()
    task_gid = get_task_gid_from_url(first_url)
    if not pat or not task_gid:
        messagebox.showwarning("Thiếu thông tin", "Nhập PAT và ít nhất một Task URL hợp lệ vào ô.")
        return
    try:
        task = _asana_get(pat, f"https://app.asana.com/api/1.0/tasks/{task_gid}",
                          params={"opt_fields": "memberships.project.gid,custom_fields"})
        
        win = tk.Toplevel(root)
        win.title(f"Custom Fields cho Task {task_gid}")
        win.geometry("700x500")
        win.transient(root)
        win.grab_set()

        text_area = tk.Text(win, wrap="word", font=("Courier New", 10), relief="sunken", borderwidth=1, padx=5, pady=5)
        text_area.pack(expand=True, fill="both", padx=8, pady=8)
        
        lines = []
        custom_fields = task.get("custom_fields", [])
        
        if not custom_fields:
            lines.append("Không có custom field nào được gắn vào task này.")
        else:
            lines.append("--- CÁC CUSTOM FIELD TRÊN TASK ---")
            for field in custom_fields:
                lines.append(f"\nFIELD NAME : {field.get('name', 'N/A')}")
                lines.append(f"FIELD GID  : {field.get('gid', 'N/A')}")
                lines.append(f"FIELD TYPE : {field.get('resource_type')} / {field.get('type')}")
                if field.get('enum_value'):
                    lines.append(f"  - VALUE NAME : {field['enum_value'].get('name', 'N/A')}")
                    lines.append(f"  - OPTION GID : {field['enum_value'].get('gid', 'N/A')}")
            lines.append("\n" + "="*40 + "\n")

        project_gids = sorted({m["project"]["gid"] for m in task.get("memberships", []) if "project" in m})
        if not project_gids:
            lines.append("Task không thuộc project nào.")
        else:
            lines.append("--- CÁC CUSTOM FIELD CÓ SẴN TRONG PROJECT ---")

        for pg in project_gids:
            settings = _asana_get(
                pat, f"https://app.asana.com/api/1.0/projects/{pg}/custom_field_settings",
                params={"opt_fields": "custom_field,custom_field.name,custom_field.gid,custom_field.type,custom_field.enum_options"}
            )
            for s in settings:
                cf = s["custom_field"]
                lines.append(f"\nFIELD NAME : {cf.get('name', 'N/A')}")
                lines.append(f"FIELD GID  : {cf.get('gid', 'N/A')}")
                if cf.get("type") == "enum" and cf.get("enum_options"):
                    for opt in cf["enum_options"]:
                        lines.append(f"  - OPTION: '{opt.get('name')}'  (GID: {opt.get('gid')})")
        
        text_area.insert("1.0", "\n".join(lines))
        text_area.config(state="disabled")

    except requests.exceptions.RequestException as e:
        messagebox.showerror("Lỗi Asana", f"Không thể liệt kê field:\n{e}")

def auto_fill_gids():
    pat = main_asana_pat_var.get().strip()
    first_url = task_urls_text.get("1.0", "1.0 lineend").strip()
    task_gid = get_task_gid_from_url(first_url)
    if not pat:
        messagebox.showwarning("Thiếu PAT", "Vui lòng nhập PAT đang được chọn.")
        return
    if not task_gid:
        messagebox.showwarning("URL sai", "Task URL đầu tiên không hợp lệ.")
        return
    
    messagebox.showinfo("Tự động tìm GID", "Đang tìm field 'Progress'/'Status' và option 'Done'...\nVui lòng chờ.")
    root.update_idletasks()
    
    field_gid, done_gid = find_progress_and_done_option(pat, task_gid)
    if field_gid and done_gid:
        asana_field_gid_var.set(field_gid)
        asana_option_gid_var.set(done_gid)
        messagebox.showinfo("Tìm GID", "Đã điền Progress Field GID và Done Option GID.")
    else:
        messagebox.showerror("Không tìm thấy", "Không tìm được field 'Progress/Status/Trạng thái' hoặc option 'Done' trên project của task.")

# ----------------- UI BUILD -----------------
root = dnd.TkinterDnD.Tk()
root.title(APP_TITLE)
root.geometry("1360x860")
root.minsize(1120, 720)
root.configure(bg="#f7f8fd")
root.option_add("*Font", ("Segoe UI", 9))

style = ttk.Style(root)
try:
    style.theme_use("clam")
except tk.TclError:
    pass
style.configure("TFrame", background="#ffffff")
style.configure("Shell.TFrame", background="#f7f8fd")
style.configure("TLabel", background="#ffffff", foreground="#171b24")
style.configure("Shell.TLabel", background="#f7f8fd", foreground="#626b7a")
style.configure("Title.TLabel", background="#f7f8fd", foreground="#171b24", font=("Segoe UI Semibold", 17))
style.configure("TLabelframe", background="#ffffff", bordercolor="#d7deea", relief="solid")
style.configure("TLabelframe.Label", background="#ffffff", foreground="#171b24", font=("Segoe UI Semibold", 10))
style.configure("TEntry", fieldbackground="#f1f4fb", bordercolor="#d7deea", padding=5)
style.configure("TCombobox", fieldbackground="#f1f4fb", bordercolor="#d7deea", padding=4)
style.configure("TButton", padding=(10, 6))
style.configure("Primary.TButton", background="#2563eb", foreground="#ffffff", padding=(12, 8), font=("Segoe UI Semibold", 9))
style.map("Primary.TButton", background=[("active", "#1d4ed8"), ("disabled", "#a8c5fb")])
style.configure("Image.TButton", background="#059669", foreground="#ffffff", padding=(12, 8), font=("Segoe UI Semibold", 9))
style.map("Image.TButton", background=[("active", "#047857"), ("disabled", "#a7d8c7")])
style.configure("Danger.TButton", background="#e11d48", foreground="#ffffff", padding=(10, 8))
style.map("Danger.TButton", background=[("active", "#be123c"), ("disabled", "#f8b4c4")])
style.configure("Status.Horizontal.TProgressbar", background="#2563eb", troughcolor="#e8edf8")

main = ttk.Frame(root, padding=14, style="Shell.TFrame")
main.pack(fill="both", expand=True)

# Vars
(input_var, output_var, mode_var, bg_option_var, color_value, blur_value,
 move_custom_link_var, user_email_var,
 asana_task_url_var, asana_field_gid_var, asana_option_gid_var,
 main_asana_pat_var) = (tk.StringVar() for _ in range(12))

use_asana_var         = tk.BooleanVar()
drive_download_root_var = tk.StringVar()
drive_auto_rename_var = tk.BooleanVar(value=False)
drive_oauth_client_var = tk.StringVar()
local_image_input_var = tk.StringVar()
app_discovery_root_var = tk.StringVar()
drive_auth_status_var = tk.StringVar(value="Drive auth: Chưa có oauth_client.json")
drive_import_status_var = tk.StringVar(
    value="Dán link Drive video/ảnh; ảnh Image Ads sẽ upload vào đúng app đã chọn."
)
image_upload_status_var = tk.StringVar(
    value="Chọn folder Theme; tool giữ nguyên ảnh và tự tạo YYMM/YYMMDD."
)
app_sync_status_var = tk.StringVar(value="Danh sách app đang dùng dữ liệu cache local.")
output_naming_mode_var = tk.StringVar(value="OS")
w2w_flow_name_var = tk.StringVar()

# Load
load_config()
load_custom_links()
drive_root_from_config = os.path.abspath(config.get("drive_download_root", os.path.join(BASE_DIR, "drive_downloads")))
input_dirs = []
for p in config.get("input_folders", []):
    if not os.path.isdir(p):
        continue
    try:
        if os.path.commonpath([os.path.abspath(p), drive_root_from_config]) == drive_root_from_config:
            continue
    except ValueError:
        pass
    input_dirs.append(p)
output_var.set(config.get("output_folder",""))
mode_var.set("4_sizes")
bg_option_var.set(config.get("bg_style","color"))
color_value.set(config.get("color_color","#FEFBE7"))
blur_value.set(config.get("blur_value","30"))
move_custom_link_var.set(config.get("move_destination",""))
user_email_var.set(config.get("user_email",""))
asana_field_gid_var.set(config.get("asana_field_gid",""))
asana_option_gid_var.set(config.get("asana_option_gid",""))
use_asana_var.set(False)
main_asana_pat_var.set(config.get("asana_pat_main", ""))
drive_download_root_var.set(config.get("drive_download_root", os.path.join(BASE_DIR, "drive_downloads")))
drive_auto_rename_var.set(config.get("drive_auto_rename", False))
drive_oauth_client_var.set(config.get("drive_oauth_client_file", os.path.join(BASE_DIR, "oauth_client.json")))
local_image_input_var.set(config.get("local_image_input_folder", ""))
app_discovery_root_var.set(
    config.get("app_discovery_root", DEFAULT_APP_DISCOVERY_ROOT)
)
local_image_folders_selected[:] = [
    os.path.abspath(path)
    for path in config.get("local_image_input_folders", [])
    if os.path.isdir(path)
]
output_naming_mode_var.set(str(config.get("output_naming_mode", "OS")).strip().upper() or "OS")
w2w_flow_name_var.set(config.get("w2w_flow_name", ""))
_selected_app_set.update(config.get("selected_apps", []))
_selected_app_set.intersection_update(custom_links.keys())
if not _selected_app_set and move_custom_link_var.get() in custom_links:
    _selected_app_set.add(move_custom_link_var.get())
if _selected_app_set:
    move_custom_link_var.set(sorted(_selected_app_set)[0])

refresh_drive_auth_status_text()

def update_summary():
    apps = get_selected_apps()
    app_txt = ", ".join(apps) if apps else "Chưa chọn app"
    txt = f"{app_txt}   |   Output: {output_var.get() or 'Chua chon'}"
    summary_lbl.config(text=txt)

summary = ttk.Frame(main, padding=(2,0,2,10), style="Shell.TFrame")
main.columnconfigure(0, weight=7, minsize=760)
main.columnconfigure(1, weight=5, minsize=430)
main.rowconfigure(1, weight=1)
summary.grid(row=0,column=0,sticky="ew", columnspan=2)
ttk.Label(summary, text="Auto Resize - Google Drive / Drive local", style="Title.TLabel").pack(anchor="w")
summary_lbl = ttk.Label(summary, text="", anchor="w", style="Shell.TLabel")
summary_lbl.pack(fill="x", pady=(4, 0))
update_summary()

left_col = ttk.Frame(main, style="Shell.TFrame")
left_col.grid(row=1, column=0, sticky="nsew")
left_col.columnconfigure(0, weight=1)
left_col.rowconfigure(1, weight=1)

right_col = ttk.Frame(main, style="Shell.TFrame")
right_col.grid(row=1, column=1, sticky="nsew", padx=(12,0))
right_col.columnconfigure(0, weight=1)
right_col.rowconfigure(0, weight=1)

# LEFT COLUMN
f1 = ttk.LabelFrame(left_col, text="1. Nguồn Google Drive và thư mục đầu ra", padding=12)
f1.grid(row=0,column=0,sticky="nsew",pady=(0,6))
f1.columnconfigure(0, weight=1); f1.columnconfigure(1, weight=0)
f1.rowconfigure(3, weight=0, minsize=0)

input_listbox = tk.Listbox(f1, selectmode=tk.EXTENDED, height=4, bg="#f1f4fb", fg="#171b24",
                           selectbackground="#dbeafe", selectforeground="#171b24",
                           highlightthickness=1, highlightbackground="#d7deea", relief="flat")
input_listbox.grid(row=3, column=0, sticky="nsew")
scroll1 = ttk.Scrollbar(f1, orient="vertical", command=input_listbox.yview)
input_listbox.configure(yscrollcommand=scroll1.set)
scroll1.grid(row=3, column=1, sticky="ns", padx=(4,0))
input_listbox.drop_target_register(dnd.DND_FILES)
input_listbox.dnd_bind('<<Drop>>', lambda e: add_input_paths(parse_drop_paths(e.data)))

btns = ttk.Frame(f1); btns.grid(row=2,column=0,columnspan=2,sticky="ew",pady=(6,4))
ttk.Label(btns, text="INPUT ĐƯA VÀO RESIZE", foreground="#626b7a").pack(side="left", padx=(0,12))
ttk.Button(btns, text="Thêm folder local", command=lambda: add_input_paths([d]) if (d:=filedialog.askdirectory()) else None).pack(side="left")
ttk.Button(btns, text="Xoá chọn", command=lambda: remove_selected_inputs()).pack(side="left", padx=4)
ttk.Button(btns, text="Xoá hết", command=lambda: clear_all_inputs()).pack(side="left")
paste_inputs_btn = ttk.Button(btns, text="Dán đường dẫn", command=lambda: add_input_paths(parse_drop_paths(pyperclip.paste() or "")) if pyperclip else None)
paste_inputs_btn.pack(side="left", padx=4)
input_listbox.grid_remove()
scroll1.grid_remove()
btns.grid_remove()

drive_box = ttk.LabelFrame(f1, text="Nguồn Google Drive - Video / Image Ads", padding=10)
drive_box.grid(row=0, column=0, columnspan=2, sticky="ew")
drive_box.columnconfigure(0, weight=1)
ttk.Label(drive_box, text="Link file hoặc folder Google Drive:").grid(row=0, column=0, columnspan=4, sticky="w")
drive_links_text = tk.Text(drive_box, height=2, wrap="none", font=("Segoe UI", 9),
                           bg="#f1f4fb", fg="#171b24", insertbackground="#171b24",
                           highlightthickness=1, highlightbackground="#d7deea", relief="flat")
drive_links_text.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(4,0))
drive_oauth_row = ttk.Frame(drive_box)
drive_oauth_row.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6,0))
drive_oauth_row.columnconfigure(1, weight=1)
ttk.Label(drive_oauth_row, text="OAuth client JSON:").grid(row=0, column=0, sticky="w")
ttk.Entry(drive_oauth_row, textvariable=drive_oauth_client_var).grid(row=0, column=1, sticky="ew", padx=4)
ttk.Button(
    drive_oauth_row,
    text="Chon...",
    command=lambda: drive_oauth_client_var.set(filedialog.askopenfilename(filetypes=[["JSON","*.json"]]) or drive_oauth_client_var.get())
).grid(row=0, column=2)
ttk.Button(
    drive_oauth_row,
    text="Đăng nhập Google",
    command=drive_oauth_login_worker,
).grid(row=0, column=3, padx=(4,4))
ttk.Button(drive_oauth_row, text="Đăng xuất", command=drive_oauth_logout).grid(row=0, column=4)
ttk.Label(drive_oauth_row, textvariable=drive_auth_status_var, foreground="#2563eb").grid(
    row=1, column=0, columnspan=5, sticky="w", pady=(4,0)
)
drive_opts = ttk.Frame(drive_box)
drive_opts.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6,0))
drive_opts.columnconfigure(1, weight=1)
ttk.Label(drive_opts, text="Lưu file tải về:").grid(row=0, column=0, sticky="w")
ttk.Entry(drive_opts, textvariable=drive_download_root_var).grid(row=0, column=1, sticky="ew", padx=4)
ttk.Button(drive_opts, text="Chọn...", command=lambda: drive_download_root_var.set(filedialog.askdirectory() or drive_download_root_var.get())).grid(row=0, column=2)
ttk.Checkbutton(drive_opts, text="Đổi tên theo format", variable=drive_auto_rename_var, command=mark_dirty).grid(row=0, column=3, padx=(8,0))
drive_btns = ttk.Frame(drive_box)
drive_btns.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(6,0))
for button_column in range(2):
    drive_btns.columnconfigure(button_column, weight=1)
drive_download_btn = ttk.Button(
    drive_btns,
    text="Chỉ tải file",
    command=lambda: download_drive_links(False, True),
)
drive_download_btn.grid(row=0, column=0, sticky="ew", padx=(0,2))
drive_download_run_btn = ttk.Button(
    drive_btns,
    text="Tải và xử lý",
    style="Primary.TButton",
    command=lambda: download_drive_links(True),
)
drive_download_run_btn.grid(row=0, column=1, sticky="ew", padx=(2,0))
drive_review_btn = ttk.Button(drive_box, text="Rà tên video Drive", state="disabled",
                               command=lambda: open_drive_asset_editor(False))
drive_review_btn.grid(row=5, column=3, sticky="e", pady=(5,0))
ttk.Label(drive_box, textvariable=drive_import_status_var, foreground="#0f9f6e").grid(
    row=5, column=0, columnspan=3, sticky="w", pady=(5,0))
out = ttk.Frame(drive_box); out.grid(row=6,column=0,columnspan=4,sticky="ew",pady=(8,0))
out.columnconfigure(1, weight=1)
ttk.Label(out, text="Thư mục output:").grid(row=0,column=0,sticky="w")
output_entry = ttk.Entry(out, textvariable=output_var)
output_entry.grid(row=0,column=1,sticky="ew",padx=4)
output_entry.drop_target_register(dnd.DND_FILES)
output_entry.dnd_bind('<<Drop>>', set_output_path_from_drop)
def suggest_output():
    app = move_custom_link_var.get() or "Output"
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M")
    base = os.path.join(os.path.expanduser("~"), "Desktop", app, ts)
    output_var.set(base); mark_dirty()
suggest_out_btn = ttk.Button(out, text="Tạo mới", command=suggest_output)
suggest_out_btn.grid(row=0,column=2,padx=4)
ttk.Button(out, text="Chọn...", command=lambda: output_var.set(filedialog.askdirectory() or output_var.get())).grid(row=0,column=3)

image_upload_box = ttk.LabelFrame(
    left_col,
    text="3. Upload Image Ads local (không resize)",
    padding=10,
)
image_upload_box.grid(row=2, column=0, sticky="ew", pady=6)
image_upload_box.columnconfigure(1, weight=1)
ttk.Label(image_upload_box, text="Folder Theme:").grid(row=0, column=0, sticky="nw", pady=3)
local_image_folder_listbox = tk.Listbox(
    image_upload_box,
    height=3,
    selectmode=tk.EXTENDED,
    exportselection=False,
)
local_image_folder_listbox.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=4)
local_image_folder_listbox.drop_target_register(dnd.DND_FILES)
local_image_folder_listbox.dnd_bind('<<Drop>>', set_local_image_path_from_drop)
local_image_browse_btn = ttk.Button(
    image_upload_box,
    text="Thêm folder...",
    command=add_local_image_folder_from_dialog,
)
local_image_browse_btn.grid(row=0, column=2, sticky="ew", padx=(0,4))
local_image_remove_btn = ttk.Button(
    image_upload_box,
    text="Xóa chọn",
    command=remove_selected_local_image_folders,
)
local_image_remove_btn.grid(row=1, column=2, sticky="ew", padx=(0,4), pady=2)
local_image_clear_btn = ttk.Button(
    image_upload_box,
    text="Xóa hết",
    command=clear_local_image_folders,
)
local_image_clear_btn.grid(row=2, column=2, sticky="ew", padx=(0,4))
upload_image_btn = ttk.Button(
    image_upload_box,
    text="UPLOAD ẢNH",
    style="Image.TButton",
    command=upload_local_images_only,
)
upload_image_btn.grid(row=0, column=3, rowspan=3, sticky="nsew")
ttk.Label(
    image_upload_box,
    textvariable=image_upload_status_var,
    foreground="#059669",
).grid(row=3, column=0, columnspan=4, sticky="w", pady=(6,0))
refresh_local_image_folder_list()

f2 = ttk.LabelFrame(left_col, text="4. Kích thước resize video", padding=10)
f2.grid(row=3,column=0,sticky="ew",pady=6)
name_row = ttk.Frame(f2); name_row.pack(fill="x", pady=(0,8))
ttk.Label(name_row, text="Kiểu tên output:").pack(side="left")
ttk.Radiobutton(name_row, text="OS", variable=output_naming_mode_var, value="OS", command=mark_dirty).pack(side="left", padx=6)
ttk.Radiobutton(name_row, text="W2W", variable=output_naming_mode_var, value="W2W", command=mark_dirty).pack(side="left", padx=6)
ttk.Radiobutton(name_row, text="W2W Outsource", variable=output_naming_mode_var, value="W2WOS", command=mark_dirty).pack(side="left", padx=6)
ttk.Label(name_row, text="Tên luồng tự lấy từ tên video", foreground="#626b7a").pack(side="left", padx=(12,4))
row = ttk.Frame(f2); row.pack(fill="x")
ttk.Label(row, text="Gói:").pack(side="left")
ttk.Radiobutton(row, text="4 kích thước chính (9:16, 1:1, 16:9, 4:5)", variable=mode_var, value="4_sizes", command=mark_dirty).pack(side="left", padx=6)

f3 = ttk.LabelFrame(left_col, text="5. Xử lý nền video", padding=10)
f3.grid(row=4,column=0,sticky="ew",pady=6)
f3.columnconfigure(3, weight=1)
ttk.Label(f3,text="Kiểu:").grid(row=0,column=0,sticky="w")
bg_combo = ttk.Combobox(f3, textvariable=bg_option_var, values=["color","blur","none","scale_fill"], state="readonly", width=10)
bg_combo.grid(row=0,column=1,sticky="w",padx=(4,8))
dyn_lbl = ttk.Label(f3,text=""); dyn_lbl.grid(row=0,column=2,sticky="e")
btn_color = ttk.Button(f3,text="Chọn màu", command=lambda: (color_value.set(colorchooser.askcolor(initialcolor=color_value.get())[1] or color_value.get()), mark_dirty()))
entry_blur = ttk.Entry(f3,textvariable=blur_value,width=6)
def _bg_change(*_):
    mark_dirty(); btn_color.grid_forget(); entry_blur.grid_forget()
    if bg_option_var.get()=="color": dyn_lbl.config(text="Màu:"); btn_color.grid(row=0,column=3,sticky="w")
    elif bg_option_var.get()=="blur": dyn_lbl.config(text="Mờ:"); entry_blur.grid(row=0,column=3,sticky="w")
bg_option_var.trace_add("write", _bg_change); _bg_change()



f6 = ttk.LabelFrame(left_col, text="2. Ứng dụng và đích Drive local", padding=10)
f6.grid(row=1, column=0, sticky="nsew", pady=6)
f6.columnconfigure(0, weight=1)

# Tag chips frame (hiển thị app đã chọn)
tag_chips_frame = tk.Frame(f6, bg="#eef2f7")
tag_chips_frame.grid(row=0, column=0, sticky="ew", pady=(0,4))

def _refresh_tag_chips():
    for w in tag_chips_frame.winfo_children(): w.destroy()
    for tag in sorted(_selected_app_set):
        chip = tk.Frame(tag_chips_frame, bg="#d0e8ff", bd=1, relief="solid")
        chip.pack(side="left", padx=2, pady=2)
        tk.Label(chip, text=tag, bg="#d0e8ff", font=("Segoe UI", 8)).pack(side="left", padx=(4,0))
        tk.Button(chip, text="x", font=("Segoe UI", 7), bg="#d0e8ff", bd=0, fg="red",
                  command=lambda t=tag: (_selected_app_set.discard(t), _refresh_app_list(), _refresh_tag_chips(), update_summary(), mark_dirty())
                  ).pack(side="left", padx=(2,2))

# Search
search_row = ttk.Frame(f6); search_row.grid(row=1, column=0, sticky="ew", pady=(4,8))
search_row.columnconfigure(1, weight=1)
app_search_var = tk.StringVar()
ttk.Label(search_row, text="Tìm app:").grid(row=0, column=0, sticky="w")
app_search_entry = ttk.Entry(search_row, textvariable=app_search_var)
app_search_entry.grid(row=0, column=1, sticky="ew", padx=4)
select_all_apps_btn = ttk.Button(search_row, text="Chọn hết", command=lambda: _select_all_visible())
select_all_apps_btn.grid(row=0, column=2, padx=2)
deselect_all_apps_btn = ttk.Button(search_row, text="Bỏ hết", command=lambda: _deselect_all())
deselect_all_apps_btn.grid(row=0, column=3, padx=2)

app_sync_row = ttk.Frame(f6)
app_sync_row.grid(row=2, column=0, sticky="ew", pady=(0, 6))
app_sync_row.columnconfigure(0, weight=1)
ttk.Label(
    app_sync_row,
    textvariable=app_sync_status_var,
    foreground="#2563eb",
).grid(row=0, column=0, sticky="w")
app_sync_btn = ttk.Button(
    app_sync_row,
    text="Đồng bộ app",
    command=lambda: sync_apps_from_drive(True),
)
app_sync_btn.grid(row=0, column=1, padx=2)
create_app_folders_btn = ttk.Button(
    app_sync_row,
    text="Tạo thư mục thiếu",
    command=lambda: create_missing_app_structure(),
)
create_app_folders_btn.grid(row=0, column=2, padx=2)
manage_apps_btn = ttk.Button(
    app_sync_row,
    text="Quản lý...",
    command=lambda: open_custom_links_manager(),
)
manage_apps_btn.grid(row=0, column=3, padx=(2, 0))
_selection_controls.extend([
    app_search_entry,
    select_all_apps_btn,
    deselect_all_apps_btn,
    app_sync_btn,
    create_app_folders_btn,
    manage_apps_btn,
])

# App checkbox list
app_list_frame = ttk.Frame(f6)
app_list_frame.grid(row=3, column=0, sticky="nsew")
f6.rowconfigure(3, weight=1)
app_canvas = tk.Canvas(app_list_frame, height=220, borderwidth=0, highlightthickness=0, bg="#ffffff")
app_scrollbar = ttk.Scrollbar(app_list_frame, orient="vertical", command=app_canvas.yview)
app_canvas.configure(yscrollcommand=app_scrollbar.set)
app_canvas.pack(side="left", fill="both", expand=True)
app_scrollbar.pack(side="right", fill="y")
app_inner_frame = ttk.Frame(app_canvas)
_app_canvas_win = app_canvas.create_window((0,0), window=app_inner_frame, anchor="nw")

# Keep inner frame same width as canvas
def _on_canvas_resize(event):
    app_canvas.itemconfig(_app_canvas_win, width=event.width)
app_canvas.bind("<Configure>", _on_canvas_resize)
app_inner_frame.bind("<Configure>", lambda e: app_canvas.configure(scrollregion=app_canvas.bbox("all")))

# Enable mousewheel scrolling
def _on_app_mousewheel(event):
    app_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
app_canvas.bind("<Enter>", lambda e: app_canvas.bind_all("<MouseWheel>", _on_app_mousewheel))
app_canvas.bind("<Leave>", lambda e: app_canvas.unbind_all("<MouseWheel>"))

def _refresh_app_list(*_):
    for w in app_inner_frame.winfo_children(): w.destroy()
    _app_check_vars.clear()
    _app_check_widgets.clear()
    query = app_search_var.get().lower().strip()
    all_keys = sorted(custom_links.keys())
    # Sort: selected first, then pinned, then others
    selected = [k for k in all_keys if k in _selected_app_set]
    pinned = [k for k in all_keys if k not in _selected_app_set and custom_links.get(k,{}).get("pinned")]
    others = [k for k in all_keys if k not in _selected_app_set and not custom_links.get(k,{}).get("pinned")]
    ordered = selected + pinned + others
    for key in ordered:
        if query and query not in key.lower(): continue
        var = tk.BooleanVar(value=(key in _selected_app_set))
        _app_check_vars[key] = var
        prefix = "✔ " if key in _selected_app_set else ("⭐ " if custom_links.get(key,{}).get("pinned") else "")
        cb = ttk.Checkbutton(app_inner_frame, text=f"{prefix}{key}", variable=var,
                             command=lambda k=key, v=var: _on_app_toggle(k, v))
        if _ui_processing:
            cb.config(state=tk.DISABLED)
        _app_check_widgets[key] = cb
        cb.pack(anchor="w", padx=2, pady=0, ipady=0)
    # Force update scrollregion
    app_inner_frame.update_idletasks()
    app_canvas.configure(scrollregion=app_canvas.bbox("all"))

def _on_app_toggle(key, var):
    if var.get(): _selected_app_set.add(key)
    else: _selected_app_set.discard(key)
    move_custom_link_var.set(sorted(_selected_app_set)[0] if _selected_app_set else "")
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()

def _select_all_visible():
    for key, var in _app_check_vars.items():
        _selected_app_set.add(key)
        var.set(True)
    move_custom_link_var.set(sorted(_selected_app_set)[0] if _selected_app_set else "")
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()

def _deselect_all():
    _selected_app_set.clear()
    move_custom_link_var.set("")
    for var in _app_check_vars.values(): var.set(False)
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()


def _configured_app_discovery_root():
    return configured_path_for_platform(app_discovery_root_var.get().strip())


def _set_app_sync_running(is_running):
    global _app_sync_running
    _app_sync_running = is_running
    state = tk.DISABLED if is_running or _ui_processing else tk.NORMAL
    app_sync_btn.config(state=state)
    create_app_folders_btn.config(state=state)


def _schedule_next_app_sync():
    global _app_sync_after_id
    if _app_sync_after_id is not None:
        try:
            root.after_cancel(_app_sync_after_id)
        except (tk.TclError, ValueError):
            pass
    _app_sync_after_id = root.after(60_000, lambda: sync_apps_from_drive(False))


def _finish_app_sync(discovered, missing, show_dialog=False, created_count=0):
    global custom_links, _last_discovered_apps
    old_links = custom_links
    merged, added, updated = merge_discovered_apps(old_links, discovered)
    custom_links = merged
    _last_discovered_apps = discovered
    if merged != old_links:
        save_custom_links()

    _selected_app_set.intersection_update(custom_links.keys())
    _refresh_app_list()
    _refresh_tag_chips()
    move_custom_link_combobox["values"] = sorted(custom_links.keys())
    app_sync_status_var.set(
        f"Đã đồng bộ {len(discovered)} app"
        f" | thêm {len(added)}"
        f" | thiếu {len(missing)} thư mục"
    )
    _set_app_sync_running(False)
    update_summary()
    _schedule_next_app_sync()

    if show_dialog:
        details = [
            f"Đã tìm thấy: {len(discovered)} app",
            f"App mới: {len(added)}",
            f"App được bổ sung đường dẫn trống: {len(updated)}",
            f"Thư mục vừa tạo: {created_count}",
            f"Thư mục còn thiếu: {len(missing)}",
        ]
        messagebox.showinfo("Đồng bộ app", "\n".join(details))


def _finish_app_sync_error(error_text, show_dialog=False):
    app_sync_status_var.set(
        "Không truy cập được Drive; đang tiếp tục dùng danh sách app cache local."
    )
    _set_app_sync_running(False)
    _schedule_next_app_sync()
    if show_dialog:
        messagebox.showerror("Đồng bộ app", error_text)


def sync_apps_from_drive(show_dialog=False):
    global _app_sync_after_id
    if _app_sync_after_id is not None:
        try:
            root.after_cancel(_app_sync_after_id)
        except (tk.TclError, ValueError):
            pass
        _app_sync_after_id = None
    if _app_sync_running:
        _schedule_next_app_sync()
        return
    if _ui_processing:
        if show_dialog:
            messagebox.showwarning("Đồng bộ app", "Hãy chờ lượt xử lý hiện tại hoàn tất.")
        _schedule_next_app_sync()
        return
    discovery_root = _configured_app_discovery_root()
    app_sync_status_var.set("Đang quét ứng dụng mới trên Drive...")
    _set_app_sync_running(True)

    def worker():
        try:
            discovered = discover_apps(discovery_root)
            missing = missing_standard_directories(discovered)
        except Exception as exc:
            error_text = str(exc).strip() or "Không đồng bộ được danh sách app."
            root.after(0, lambda text=error_text: _finish_app_sync_error(text, show_dialog))
            return
        root.after(0, lambda: _finish_app_sync(discovered, missing, show_dialog))

    threading.Thread(target=worker, daemon=True).start()


def create_missing_app_structure():
    if _app_sync_running or _ui_processing:
        return
    discovery_root = _configured_app_discovery_root()
    app_sync_status_var.set("Đang kiểm tra cấu trúc Video và Image/Input...")
    _set_app_sync_running(True)

    def scan_worker():
        try:
            discovered = discover_apps(discovery_root)
            missing = missing_standard_directories(discovered)
        except Exception as exc:
            error_text = str(exc).strip() or "Không kiểm tra được cấu trúc app."
            root.after(0, lambda text=error_text: _finish_app_sync_error(text, True))
            return
        root.after(0, lambda: offer_creation(discovered, missing))

    def offer_creation(discovered, missing):
        if not missing:
            _finish_app_sync(discovered, missing, False)
            messagebox.showinfo(
                "Cấu trúc app",
                "Tất cả app đã có đủ Creative Ads/Video và Creative Ads/Image/Input.",
            )
            return
        preview = "\n".join(
            f"• {app_name}: {'Video' if key == 'video_folder' else 'Image/Input'}"
            for app_name, key, _path in missing[:15]
        )
        if len(missing) > 15:
            preview += f"\n• ... và {len(missing) - 15} thư mục khác"
        confirmed = messagebox.askyesno(
            "Tạo thư mục còn thiếu",
            f"Phát hiện {len(missing)} thư mục còn thiếu:\n\n{preview}"
            "\n\nChỉ tạo Video và Image/Input bên trong Creative Ads. Tiếp tục?",
        )
        if not confirmed:
            _finish_app_sync(discovered, missing, False)
            return

        def create_worker():
            try:
                created = create_missing_standard_directories(
                    discovery_root,
                    discovered,
                )
                refreshed = discover_apps(discovery_root)
                remaining = missing_standard_directories(refreshed)
            except Exception as exc:
                error_text = str(exc).strip() or "Không tạo được cấu trúc app."
                root.after(0, lambda text=error_text: _finish_app_sync_error(text, True))
                return
            root.after(
                0,
                lambda: _finish_app_sync(
                    refreshed,
                    remaining,
                    show_dialog=True,
                    created_count=len(created),
                ),
            )

        app_sync_status_var.set("Đang tạo các thư mục còn thiếu...")
        threading.Thread(target=create_worker, daemon=True).start()

    threading.Thread(target=scan_worker, daemon=True).start()

app_search_var.trace_add("write", _refresh_app_list)
_refresh_app_list()
_refresh_tag_chips()

# Also keep move_custom_link_combobox for compatibility with app manager
move_custom_link_combobox = ttk.Combobox(state="readonly", values=sorted(list(custom_links.keys())))
# Hidden — not packed, just for the manager to update

# RIGHT COLUMN
f7 = ttk.LabelFrame(right_col, text="Kết quả output và đường dẫn Drive local", padding=12)
f7.grid(row=0, column=0, sticky="nsew", pady=(0,6))
f7.rowconfigure(0, weight=1); f7.columnconfigure(0, weight=1)
results_canvas = tk.Canvas(f7, borderwidth=0, highlightthickness=0, bg="#ffffff")
results_scrollbar = ttk.Scrollbar(f7, orient="vertical", command=results_canvas.yview)
results_canvas.configure(yscrollcommand=results_scrollbar.set)
results_canvas.grid(row=0, column=0, sticky="nsew"); results_scrollbar.grid(row=0, column=1, sticky="ns")
results_canvas_frame = ttk.Frame(results_canvas)
results_canvas.create_window((0, 0), window=results_canvas_frame, anchor="nw")
def on_frame_configure(event): results_canvas.configure(scrollregion=results_canvas.bbox("all"))
results_canvas_frame.bind("<Configure>", on_frame_configure); results_canvas_frame.columnconfigure(0, weight=1)
results_empty = ttk.Label(results_canvas_frame, text="Kết quả output và đường dẫn drive local sẽ hiển thị tại đây sau khi chạy.",
                          foreground="#626b7a", padding=(4, 8), wraplength=420, justify="left")
results_empty.grid(row=0, column=0, sticky="w")
link_widgets.append(results_empty)

bottom = ttk.LabelFrame(right_col, text="Trạng thái chạy", padding=12)
bottom.grid(row=1,column=0,sticky="ew", pady=(0,0))
progress_row = ttk.Frame(bottom); progress_row.pack(fill="x")
progress_status_label = ttk.Label(progress_row, text="Sẵn sàng nhận dữ liệu", anchor="w")
progress_status_label.pack(side="left")
progress_bar = ttk.Progressbar(bottom, mode="indeterminate", style="Status.Horizontal.TProgressbar")
progress_bar.pack(fill="x", pady=(8, 10))
ctrl = ttk.Frame(bottom); ctrl.pack(fill="x")
for col, weight in enumerate((1, 1, 2, 1)):
    ctrl.columnconfigure(col, weight=weight)
copy_all_unc_btn = ttk.Button(ctrl, text="Copy Drive"); copy_all_unc_btn.grid(row=0, column=0, sticky="ew", padx=2)
copy_all_unc_btn.config(command=lambda: copy_to_clipboard("\n".join(internal_unc_links)) if internal_unc_links else messagebox.showinfo("Drive local", "Chưa có đường dẫn drive local để copy."))
save_btn = ttk.Button(ctrl, text="Lưu cài đặt", command=lambda: save_all_settings())
save_btn.grid(row=0, column=1, sticky="ew", padx=2)
process_btn = ttk.Button(ctrl, text="RESIZE", style="Primary.TButton",
                         command=_main_workflow_worker)
process_btn.grid(row=0, column=2, sticky="ew", padx=2)
cancel_btn = ttk.Button(ctrl, text="Hủy", style="Danger.TButton", state="disabled",
                        command=lambda: globals().__setitem__('cancel_flag', True))
cancel_btn.grid(row=0, column=3, sticky="ew", padx=2)
skip_btn = ttk.Button(bottom, text="Bỏ qua file đang chạy", command=lambda: skip_current(True), state="disabled")
skip_btn.pack(pady=(6,2))

# ---------- INPUT HELPERS ----------
def add_input_paths(paths):
    added = 0
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p) and p not in input_dirs:
            input_dirs.append(p); added += 1
    refresh_input_listbox()
    if added: mark_dirty()
    update_summary()

def replace_drive_input_paths(paths):
    global drive_import_dirs
    previous = {os.path.normcase(os.path.abspath(p)) for p in drive_import_dirs}
    if previous:
        input_dirs[:] = [p for p in input_dirs if os.path.normcase(os.path.abspath(p)) not in previous]
    imported = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p) and p not in imported:
            imported.append(p)
        if os.path.isdir(p) and p not in input_dirs:
            input_dirs.append(p)
    drive_import_dirs = imported
    refresh_input_listbox()
    mark_dirty()
    update_summary()

def remove_selected_inputs():
    global drive_import_dirs, drive_video_metadata, drive_rendered_output_dirs
    sel = input_listbox.curselection()
    if not sel: return
    to_remove = [input_listbox.get(i) for i in sel]
    for p in to_remove:
        if p in input_dirs: input_dirs.remove(p)
    for video_key, metadata in list(drive_video_metadata.items()):
        source_path = metadata.get("source_path", video_key)
        for removed in to_remove:
            try:
                if os.path.commonpath([os.path.abspath(source_path), os.path.abspath(removed)]) == os.path.abspath(removed):
                    drive_video_metadata.pop(video_key, None)
                    break
            except ValueError:
                pass
    drive_import_dirs = [p for p in drive_import_dirs if p not in to_remove]
    if not drive_video_metadata:
        drive_rendered_output_dirs = []
        drive_review_btn.config(state=tk.DISABLED)
    refresh_input_listbox(); mark_dirty(); update_summary()

def clear_all_inputs():
    global input_dirs, drive_import_dirs, drive_video_metadata, drive_image_downloads, drive_rendered_output_dirs
    if messagebox.askyesno("Xác nhận", "Xoá toàn bộ thư mục Input?"):
        input_dirs = []; drive_import_dirs = []; drive_video_metadata = {}; drive_image_downloads = []; drive_rendered_output_dirs = []
        refresh_input_listbox(); mark_dirty(); update_summary()
        drive_review_btn.config(state=tk.DISABLED)

def refresh_input_listbox():
    input_listbox.delete(0, tk.END)
    for p in input_dirs: input_listbox.insert(tk.END, p)

# ---------- APP MANAGER ----------
def open_custom_links_manager():
    win = tk.Toplevel(root); win.title("Quản lý App (Drive local)"); win.geometry("980x470"); win.transient(root); win.grab_set()
    left = ttk.Frame(win, padding=8); left.grid(row=0, column=0, sticky="ns")
    right = ttk.Frame(win, padding=8); right.grid(row=0, column=1, sticky="nsew"); right.columnconfigure(1, weight=1)

    ttk.Label(left, text="App:").pack(anchor="w")
    lst = tk.Listbox(left, width=26, height=12, exportselection=False); lst.pack()

    ttk.Label(right, text="Thư mục gốc app:").grid(row=0, column=0, sticky="e", pady=3)
    ttk.Entry(right, textvariable=app_discovery_root_var).grid(row=0, column=1, sticky="ew", padx=4)
    ttk.Button(
        right,
        text="Chọn…",
        command=lambda: app_discovery_root_var.set(
            filedialog.askdirectory() or app_discovery_root_var.get()
        ),
    ).grid(row=0, column=2)

    ttk.Label(right, text="Tên App:").grid(row=1, column=0, sticky="e")
    name = tk.StringVar(); ttk.Entry(right, textvariable=name).grid(row=1, column=1, sticky="ew", padx=4, columnspan=2)

    ttk.Label(right, text="Drive local Video:").grid(row=2, column=0, sticky="e", pady=3)
    video_folder = tk.StringVar(); ttk.Entry(right, textvariable=video_folder).grid(row=2, column=1, sticky="ew", padx=4)
    ttk.Button(right, text="Chọn…", command=lambda: video_folder.set(filedialog.askdirectory() or video_folder.get())).grid(row=2, column=2)

    ttk.Label(right, text="Drive local Image:").grid(row=3, column=0, sticky="e", pady=3)
    image_folder = tk.StringVar(); ttk.Entry(right, textvariable=image_folder).grid(row=3, column=1, sticky="ew", padx=4)
    ttk.Button(right, text="Chọn…", command=lambda: image_folder.set(filedialog.askdirectory() or image_folder.get())).grid(row=3, column=2)

    ttk.Label(right, text="Drive local Thumbnail:").grid(row=4, column=0, sticky="e", pady=3)
    thumbnail_folder = tk.StringVar(); ttk.Entry(right, textvariable=thumbnail_folder).grid(row=4, column=1, sticky="ew", padx=4)
    ttk.Button(
        right,
        text="Chọn…",
        command=lambda: thumbnail_folder.set(
            filedialog.askdirectory() or thumbnail_folder.get()
        ),
    ).grid(row=4, column=2)

    pin_var = tk.BooleanVar()
    ttk.Checkbutton(right, text="⭐ Ghim App", variable=pin_var).grid(row=5, column=1, sticky="w", pady=6)

    def refresh():
        current = lst.get(lst.curselection()) if lst.curselection() else None
        lst.delete(0, tk.END)
        pins = [k for k, v in custom_links.items() if v.get("pinned")]
        others = sorted([k for k in custom_links.keys() if k not in pins])
        all_keys = pins + others
        for k in all_keys: lst.insert(tk.END, k)
        move_custom_link_combobox['values'] = all_keys
        if current in all_keys:
            idx = all_keys.index(current); lst.selection_set(idx); lst.see(idx)

    def on_sel(evt=None):
        if not lst.curselection():
            name.set(""); video_folder.set(""); image_folder.set(""); thumbnail_folder.set(""); pin_var.set(False); return
        k = lst.get(lst.curselection()); d = custom_links.get(k,{})
        name.set(k)
        video_folder.set(d.get("video_folder") or d.get("folder", ""))
        image_folder.set(d.get("image_folder", ""))
        thumbnail_folder.set(thumbnail_folder_from_config(d))
        pin_var.set(d.get("pinned", False))

    def save():
        new_key = name.get().strip()
        if not new_key: return
        original_key = lst.get(lst.curselection()) if lst.curselection() else None
        original_was_selected = original_key in _selected_app_set
        if original_key and original_key != new_key and original_key in custom_links:
            del custom_links[original_key]
            _selected_app_set.discard(original_key)
        video_path = video_folder.get().strip()
        thumbnail_path = thumbnail_folder.get().strip() or thumbnail_folder_from_config({
            "video_folder": video_path,
        })
        if thumbnail_path:
            try:
                os.makedirs(thumbnail_path, exist_ok=True)
            except OSError as exc:
                messagebox.showerror(
                    "Thumbnail",
                    f"Không tạo được folder Thumbnail:\n{thumbnail_path}\n\n{exc}",
                    parent=win,
                )
                return
        custom_links[new_key] = {
            "folder": video_path,
            "video_folder": video_path,
            "image_folder": image_folder.get().strip(),
            "thumbnail_folder": thumbnail_path,
            "pinned": pin_var.get(),
            "sync_managed": False,
        }
        save_custom_links()
        if original_was_selected:
            _selected_app_set.add(new_key)
        move_custom_link_var.set(new_key)
        _refresh_app_list()
        _refresh_tag_chips()
        update_summary()
        refresh()
        try:
            all_keys = list(move_custom_link_combobox['values'])
            if new_key in all_keys:
                idx = all_keys.index(new_key)
                lst.selection_set(idx)
                lst.see(idx)
        except Exception:
            pass
        messagebox.showinfo("OK", "Đã lưu.", parent=win)
        mark_dirty()

    def delete():
        if not lst.curselection(): return
        k = lst.get(lst.curselection())
        if messagebox.askyesno("Xoá", f"Xoá app '{k}'?", parent=win):
            custom_links.pop(k, None)
            _selected_app_set.discard(k)
            move_custom_link_var.set(sorted(_selected_app_set)[0] if _selected_app_set else "")
            save_custom_links()
            _refresh_app_list()
            _refresh_tag_chips()
            update_summary()
            refresh(); name.set(""); video_folder.set(""); image_folder.set(""); thumbnail_folder.set(""); pin_var.set(False); mark_dirty()

    def duplicate():
        if not lst.curselection(): messagebox.showwarning("Chưa chọn", "Chọn App để nhân bản.", parent=win); return
        original_key = lst.get(lst.curselection()); new_key = f"{original_key} Copy"; c=2
        while new_key in custom_links: new_key = f"{original_key} Copy {c}"; c+=1
        custom_links[new_key] = custom_links[original_key].copy()
        save_custom_links(); refresh(); mark_dirty()

    btn_frame = ttk.Frame(right); btn_frame.grid(row=6, column=0, columnspan=3, pady=8, sticky="ew")
    ttk.Button(btn_frame, text="Lưu / Cập nhật", command=save).pack(side="left", expand=True, fill="x", padx=2)
    ttk.Button(btn_frame, text="Nhân bản", command=duplicate).pack(side="left", expand=True, fill="x", padx=2)
    ttk.Button(btn_frame, text="Xoá", command=delete).pack(side="left", expand=True, fill="x", padx=2)

    lst.bind("<<ListboxSelect>>", on_sel)
    refresh(); on_sel()

# ---------- FINAL SETUP ----------
def add_input_paths_from_clipboard():
    if not pyperclip: return
    add_input_paths(parse_drop_paths(pyperclip.paste() or ""))

root.bind("<Control-s>", lambda e: save_all_settings())
root.bind("<Control-S>", lambda e: save_all_settings())
root.bind("<Control-r>", lambda e: process_btn.invoke())
root.bind("<Control-R>", lambda e: process_btn.invoke())
root.bind("<Control-v>", lambda e: add_input_paths_from_clipboard())
root.bind("<Delete>",    lambda e: remove_selected_inputs())
root.bind("<F2>",        lambda e: open_custom_links_manager())

for v in [output_var, mode_var, bg_option_var, color_value, blur_value, move_custom_link_var,
          user_email_var, drive_download_root_var,
          drive_oauth_client_var, local_image_input_var, output_naming_mode_var,
          w2w_flow_name_var, app_discovery_root_var]:
    v.trace_add("write", mark_dirty)
drive_oauth_client_var.trace_add("write", lambda *_: refresh_drive_auth_status_text())

def _toggle_output_naming_ui(*_):
    return

_toggle_output_naming_ui()

def save_all_settings(*_):
    global _dirty
    drive_inputs = {os.path.normcase(os.path.abspath(p)) for p in drive_import_dirs}
    config["input_folders"]=[p for p in input_dirs if os.path.normcase(os.path.abspath(p)) not in drive_inputs]
    config["output_folder"]=output_var.get()
    config["mode"]=mode_var.get()
    config["bg_style"]=bg_option_var.get()
    config["color_color"]=color_value.get()
    config["blur_value"]=blur_value.get()
    config["move_destination"]=move_custom_link_var.get()
    config["selected_apps"]=list(_selected_app_set)
    config["user_email"]=user_email_var.get().strip()
    config["drive_download_root"]=drive_download_root_var.get().strip()
    config["drive_auto_rename"]=drive_auto_rename_var.get()
    config["drive_oauth_client_file"]=drive_oauth_client_var.get().strip()
    config["local_image_input_folders"]=list(local_image_folders_selected)
    config["local_image_input_folder"]=(
        local_image_folders_selected[0] if local_image_folders_selected else ""
    )
    config["output_naming_mode"]=output_naming_mode_var.get().strip().upper() or "OS"
    config["w2w_flow_name"]=w2w_flow_name_var.get().strip()
    config["app_discovery_root"]=app_discovery_root_var.get().strip()
    for retired_key in ("asana_pat", "last_asana_task_id", "asana_project_url",
                        "last_asana_task_name", "asana_field_gid", "asana_option_gid",
                        "use_asana", "asana_pat_main"):
        config.pop(retired_key, None)
    
    save_config_data(config)
    
    _dirty = False
    messagebox.showinfo("Lưu", "Đã lưu cài đặt.")

def on_close():
    global _app_sync_after_id
    if _dirty:
        ans = messagebox.askyesnocancel("Thoát", "Bạn có thay đổi chưa lưu. Lưu trước khi thoát?")
        if ans is None: return
        if ans: save_all_settings()
    if _app_sync_after_id is not None:
        try:
            root.after_cancel(_app_sync_after_id)
        except (tk.TclError, ValueError):
            pass
        _app_sync_after_id = None
    root.destroy()
root.protocol("WM_DELETE_WINDOW", on_close)

refresh_input_listbox()
update_summary()
root.after(350, lambda: sync_apps_from_drive(False))
root.mainloop()
