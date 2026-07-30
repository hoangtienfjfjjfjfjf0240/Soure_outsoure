# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, colorchooser
import os
import subprocess
import json
import threading
import shutil
import sys
import requests
import time
import re
import ssl
import tempfile
import base64
import hashlib
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import quote, urlencode, urlparse, parse_qs
from datetime import datetime, timedelta
import tkinterdnd2 as dnd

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

# ---- GCS (tuỳ chọn) ----
try:
    from google.cloud import storage
except Exception:
    storage = None

# ---- Google Drive (optional) ----
try:
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
except Exception:
    service_account = None
    AuthorizedSession = None

APP_TITLE = "Auto Workflow Tool - Local Drive + NMS Multi-Stream GCS"
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

def app_base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = app_base_dir()
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
CUSTOM_LINKS_FILE = os.path.join(BASE_DIR, "custom_links.json")

def configure_ssl_trust():
    try:
        import certifi
        certifi_bundle = certifi.where()
        cache_root = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        cache_dir = os.path.join(cache_root, "AutoResizeTool")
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
    candidates = [
        os.path.join(BASE_DIR, "bin", exe_name),
        os.path.join(BASE_DIR, "_internal", "bin", exe_name),
        os.path.join(BASE_DIR, exe_name),
        exe_name,
        name,
    ]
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
    cache_root = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    cache_dir = os.path.join(cache_root, "AutoResizeTool")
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
drive_rendered_output_dirs = []
internal_unc_links = []
cloud_console_links = []
_dirty = False
_selected_app_set = set()
_app_check_vars = {}

# --- CẤU HÌNH TÊN LUỒNG ---
gcs_streams_map = {
    "Meta": "",
    "Google": ""
}

# Danh sách kênh mặc định
DEFAULT_GOOGLE_CHANNELS = ["Application Tools T1", "Application Review"]
current_google_channels = []
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv")
DRIVE_OAUTH_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DRIVE_OAUTH_TOKEN_URI = "https://oauth2.googleapis.com/token"

# ----------------- LOAD/SAVE -----------------
def load_config():
    global config, gcs_streams_map, current_google_channels
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
    except Exception:
        config = {}

    # Defaults
    if "input_folders" not in config: config["input_folders"] = []
    if "output_folder" not in config: config["output_folder"] = ""
    if "mode" not in config: config["mode"] = "4_sizes"
    if "bg_style" not in config: config["bg_style"] = "color"
    if "color_color" not in config: config["color_color"] = "#FEFBE7"
    if "blur_value" not in config: config["blur_value"] = "30"
    if "move_destination" not in config: config["move_destination"] = ""
    if "user_email" not in config: config["user_email"] = ""
    if "asana_field_gid" not in config: config["asana_field_gid"] = ""
    if "asana_option_gid" not in config: config["asana_option_gid"] = ""
    config["use_asana"] = False
    if "use_gcs" not in config: config["use_gcs"] = False
    if "asana_pat_main" not in config: config["asana_pat_main"] = ""
    local_creds = os.path.join(BASE_DIR, "config222.json")
    if "gcs_credentials_global" not in config: config["gcs_credentials_global"] = ""
    if (not config.get("gcs_credentials_global") or not os.path.isfile(config.get("gcs_credentials_global", ""))) and os.path.isfile(local_creds):
        config["gcs_credentials_global"] = local_creds
    if "drive_download_root" not in config: config["drive_download_root"] = os.path.join(BASE_DIR, "drive_downloads")
    if "drive_auto_rename" not in config: config["drive_auto_rename"] = False
    if "drive_oauth_client_file" not in config: config["drive_oauth_client_file"] = os.path.join(BASE_DIR, "oauth_client.json")
    if "output_naming_mode" not in config: config["output_naming_mode"] = "OS"
    if "w2w_flow_name" not in config: config["w2w_flow_name"] = ""
    
    # Parent folder selected
    if "gcs_google_parent_folder" not in config: config["gcs_google_parent_folder"] = "Application Tools T1"
    
    # List of saved channels
    if "gcs_google_channels_list" not in config: 
        config["gcs_google_channels_list"] = DEFAULT_GOOGLE_CHANNELS
    
    current_google_channels = config["gcs_google_channels_list"]

    # Load GCS Streams data
    loaded_streams = config.get("gcs_streams", {})
    if "NMS Luồng 1" in loaded_streams: gcs_streams_map["Meta"] = loaded_streams["NMS Luồng 1"]
    elif "Meta" in loaded_streams: gcs_streams_map["Meta"] = loaded_streams["Meta"]

    if "NMS Luồng 2" in loaded_streams: gcs_streams_map["Google"] = loaded_streams["NMS Luồng 2"]
    elif "Google" in loaded_streams: gcs_streams_map["Google"] = loaded_streams["Google"]
    
    # Fallback legacy
    old_bucket = config.get("gcs_bucket_global", "")
    if old_bucket and not gcs_streams_map["Meta"]:
        gcs_streams_map["Meta"] = old_bucket

def save_config_data(data):
    data["gcs_streams"] = gcs_streams_map
    data["gcs_google_channels_list"] = current_google_channels
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def load_custom_links():
    global custom_links
    try:
        with open(CUSTOM_LINKS_FILE, "r", encoding="utf-8") as f:
            custom_links = json.load(f)
    except Exception:
        custom_links = {}

def save_custom_links():
    with open(CUSTOM_LINKS_FILE, "w", encoding="utf-8") as f:
        json.dump(custom_links, f, indent=4, ensure_ascii=False)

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

def sanitize_filename(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "untitled")
    name = re.sub(r"\s+", " ", name).strip()
    return name[:180] or "untitled"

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

def path_key(path):
    return os.path.normcase(os.path.abspath(path))

def initial_drive_asset_metadata(source_name):
    stem = os.path.splitext(sanitize_filename(source_name))[0]
    parts = [part.strip(" _") for part in stem.split("_") if part.strip(" _")]
    theme = parts[0] if len(parts) > 0 else ""
    app_code = parts[1] if len(parts) > 1 else ""
    label = parts[2] if len(parts) > 2 else ""
    language = parts[3].upper() if len(parts) > 3 else ""
    w2w_flow_token = parts[4] if len(parts) > 4 else ""
    return {
        "source_name": source_name,
        "theme": theme,
        "app_code": app_code,
        "label": label,
        "language": language,
        "w2w_flow_token": sanitize_filename(w2w_flow_token).strip("_ "),
        "date_code": datetime.now().strftime("%y%m%d"),
        "structured_name": bool(theme and app_code and label and language),
    }

def drive_asset_folder_name_from_values(date_code, theme, _label=""):
    month_folder = sanitize_filename(date_code[:4])
    day_folder = sanitize_filename(date_code)
    theme_folder = sanitize_filename(theme) or "_unknown"
    return os.path.join(month_folder, day_folder, theme_folder)

def drive_asset_folder_name(metadata):
    return drive_asset_folder_name_from_values(
        metadata["date_code"],
        metadata["theme"],
    )

def drive_asset_file_name(metadata, size_suffix, duration_sec):
    size_code = size_suffix.lstrip("_")
    duration_code = f"{max(int(duration_sec or 0), 0)}s"
    naming_mode = "OS"
    if "output_naming_mode_var" in globals():
        naming_mode = (output_naming_mode_var.get() or "OS").strip().upper()
    elif config.get("output_naming_mode"):
        naming_mode = str(config.get("output_naming_mode", "OS")).strip().upper()

    if naming_mode == "W2W":
        flow_token = sanitize_filename(metadata.get("w2w_flow_token", "")).strip("_ ")
        if flow_token and not flow_token.upper().startswith("W2W"):
            flow_token = f"W2W{flow_token}"
        name = f"{metadata['theme']}_{metadata['app_code']}_{metadata['label']}_{metadata['language']}_{flow_token}_{size_code}_{duration_code}_{metadata['date_code']}"
    else:
        name = f"{metadata['theme']}_{metadata['app_code']}_{metadata['label']}_{metadata['language']}_OS_{size_code}_{duration_code}_{metadata['date_code']}"
    return sanitize_filename(name) + ".mp4"

def infer_structured_asset_metadata(path):
    metadata = initial_drive_asset_metadata(os.path.basename(path))
    if not metadata.get("structured_name"):
        return None
    metadata["source_path"] = os.path.abspath(path)
    return metadata

def resolve_w2w_flow_token(metadata=None):
    flow_token = ""
    if metadata:
        flow_token = sanitize_filename((metadata.get("w2w_flow_token") or "").strip()).strip("_ ")
    if flow_token and not flow_token.upper().startswith("W2W"):
        flow_token = f"W2W{flow_token}"
    return flow_token

def validate_output_naming_metadata(metadata):
    naming_mode = "OS"
    if "output_naming_mode_var" in globals():
        naming_mode = (output_naming_mode_var.get() or "OS").strip().upper()
    elif config.get("output_naming_mode"):
        naming_mode = str(config.get("output_naming_mode", "OS")).strip().upper()
    if naming_mode == "W2W" and not resolve_w2w_flow_token(metadata):
        return "Chua co ten luong W2W trong ten video input."
    return ""

def drive_oauth_token_file():
    return os.path.join(app_cache_dir(), "drive_oauth_token.json")

def clear_drive_oauth_token():
    token_path = drive_oauth_token_file()
    try:
        if os.path.isfile(token_path):
            os.remove(token_path)
    except Exception:
        pass

def is_drive_token_revoked_error(message):
    text = (message or "").strip().lower()
    if not text:
        return False
    return (
        "token has been expired or revoked" in text
        or "invalid_grant" in text
        or "expired or revoked" in text
        or "revoked" in text
    )

def read_drive_oauth_client(oauth_client_path):
    if not oauth_client_path or not os.path.isfile(oauth_client_path):
        raise RuntimeError("Không tìm thấy file oauth_client.json cho Google Drive.")
    with open(oauth_client_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    cfg = raw.get("installed") or raw.get("web") or raw
    client_id = cfg.get("client_id", "").strip()
    client_secret = cfg.get("client_secret", "").strip()
    auth_uri = cfg.get("auth_uri") or DRIVE_OAUTH_AUTH_URI
    token_uri = cfg.get("token_uri") or DRIVE_OAUTH_TOKEN_URI
    if not client_id:
        raise RuntimeError("oauth_client.json khong co client_id hop le.")
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "auth_uri": auth_uri,
        "token_uri": token_uri,
    }

def save_drive_oauth_token(token_data):
    payload = dict(token_data or {})
    expires_in = payload.get("expires_in")
    if expires_in:
        payload["expires_at"] = int(time.time()) + int(expires_in) - 60
    os.makedirs(os.path.dirname(drive_oauth_token_file()), exist_ok=True)
    with open(drive_oauth_token_file(), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

def load_drive_oauth_token():
    token_path = drive_oauth_token_file()
    if not os.path.isfile(token_path):
        return None
    try:
        with open(token_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def drive_access_token_valid(token_data):
    if not token_data or not token_data.get("access_token"):
        return False
    return int(token_data.get("expires_at") or 0) > int(time.time()) + 30

def refresh_drive_oauth_token(client_cfg, token_data):
    refresh_token = (token_data or {}).get("refresh_token", "").strip()
    if not refresh_token:
        raise RuntimeError("Google Drive token khong co refresh_token. Hay dang nhap lai.")
    resp = requests.post(
        client_cfg["token_uri"],
        data={
            "client_id": client_cfg["client_id"],
            "client_secret": client_cfg["client_secret"],
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=60,
        verify=SSL_CA_BUNDLE or True,
    )
    data = resp.json()
    if resp.status_code >= 400:
        message = data.get("error_description") or data.get("error") or resp.text
        if is_drive_token_revoked_error(message):
            clear_drive_oauth_token()
            raise RuntimeError("Phiên đăng nhập Google Drive đã hết hạn hoặc bị thu hồi. Hãy bấm 'Đăng nhập Google' lại.")
        raise RuntimeError(message or "Không làm mới được token Google Drive.")
    merged = dict(token_data or {})
    merged.update(data)
    merged["refresh_token"] = refresh_token
    save_drive_oauth_token(merged)
    return load_drive_oauth_token()

def fetch_drive_oauth_email(session):
    try:
        about = drive_api_get(
            session,
            "https://www.googleapis.com/drive/v3/about",
            params={"fields": "user(emailAddress,displayName)"},
        ).json()
        user = about.get("user") or {}
        return user.get("emailAddress") or user.get("displayName") or ""
    except Exception:
        return ""

def run_drive_oauth_login(oauth_client_path):
    client_cfg = read_drive_oauth_client(oauth_client_path)
    verifier = secrets.token_urlsafe(64).rstrip("=")
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")

    class OAuthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            self.server.auth_code = query.get("code", [None])[0]
            self.server.auth_error = query.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if self.server.auth_code:
                self.wfile.write("<html><body><h3>Đăng nhập Google thành công.</h3>Bạn có thể đóng cửa sổ này.</body></html>".encode("utf-8"))
            else:
                self.wfile.write("<html><body><h3>Đăng nhập Google thất bại.</h3>Bạn có thể đóng cửa sổ này.</body></html>".encode("utf-8"))

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), OAuthHandler)
    server.timeout = 1
    server.auth_code = None
    server.auth_error = None
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    auth_url = client_cfg["auth_uri"] + "?" + urlencode({
        "client_id": client_cfg["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(DRIVE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })

    opened = False
    if os.name == "nt":
        try:
            os.startfile(auth_url)
            opened = True
        except Exception:
            opened = False
    if not opened:
        try:
            opened = bool(webbrowser.open(auth_url, new=1))
        except Exception:
            opened = False
    if not opened:
        if pyperclip:
            try:
                pyperclip.copy(auth_url)
            except Exception:
                pass
        raise RuntimeError(
            "Tool kh?ng m? ???c tr?nh duy?t ??ng nh?p Google tr?n m?y n?y. "
            "H?y ??t tr?nh duy?t m?c ??nh r?i th? l?i."
        )
    deadline = time.time() + 240
    while time.time() < deadline and not server.auth_code and not server.auth_error:
        server.handle_request()
    server.server_close()

    if server.auth_error:
        raise RuntimeError(f"Google OAuth loi: {server.auth_error}")
    if not server.auth_code:
        raise RuntimeError("Het thoi gian cho dang nhap Google. Hay thu lai.")

    resp = requests.post(
        client_cfg["token_uri"],
        data={
            "client_id": client_cfg["client_id"],
            "client_secret": client_cfg["client_secret"],
            "code": server.auth_code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
        timeout=60,
        verify=SSL_CA_BUNDLE or True,
    )
    data = resp.json()
    if resp.status_code >= 400:
        raise RuntimeError(data.get("error_description") or data.get("error") or resp.text)
    save_drive_oauth_token(data)
    return load_drive_oauth_token()

def make_drive_oauth_session(oauth_client_path, interactive=False):
    client_cfg = read_drive_oauth_client(oauth_client_path)
    token_data = load_drive_oauth_token()
    if not token_data and not interactive:
        raise RuntimeError("Chưa đăng nhập Google Drive trên máy này.")
    if not token_data and interactive:
        token_data = run_drive_oauth_login(oauth_client_path)
    if token_data and not drive_access_token_valid(token_data):
        try:
            token_data = refresh_drive_oauth_token(client_cfg, token_data)
        except Exception as e:
            message = str(e).strip() or "Google Drive token không hợp lệ."
            if interactive and is_drive_token_revoked_error(message):
                clear_drive_oauth_token()
                token_data = run_drive_oauth_login(oauth_client_path)
            else:
                raise RuntimeError(message)
    if not token_data or not token_data.get("access_token"):
        raise RuntimeError("Không lấy được access token Google Drive.")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token_data['access_token']}"})
    session.verify = SSL_CA_BUNDLE or True
    return session, fetch_drive_oauth_email(session)

def make_drive_session(creds_path, interactive_oauth=False):
    if not service_account or not AuthorizedSession:
        raise RuntimeError("Chưa cài google-auth. Cài: pip install google-auth")
    if not creds_path or not os.path.isfile(creds_path):
        raise RuntimeError("Chưa chọn đúng Credentials JSON cho service account.")
    creds = service_account.Credentials.from_service_account_file(creds_path, scopes=DRIVE_SCOPES)
    session = AuthorizedSession(creds)
    if SSL_CA_BUNDLE:
        session.verify = SSL_CA_BUNDLE
    return session

def drive_api_get(session, url, params=None, stream=False):
    r = session.get(url, params=params or {}, stream=stream, timeout=60)
    if r.status_code == 404:
        raise RuntimeError("Không thấy file/folder Drive. Hãy share cho service account.")
    if r.status_code == 403:
        raise RuntimeError("Service account chưa có quyền đọc file/folder Drive hoặc Drive API chưa bật.")
    r.raise_for_status()
    return r

def make_drive_session(creds_path, interactive_oauth=False):
    oauth_path = (drive_oauth_client_var.get().strip() if "drive_oauth_client_var" in globals() else "").strip()
    if oauth_path and os.path.isfile(oauth_path):
        session, email = make_drive_oauth_session(oauth_path, interactive=interactive_oauth)
        return session, {"mode": "oauth", "email": email, "label": email or "OAuth Google"}
    if not service_account or not AuthorizedSession:
        raise RuntimeError("Không có oauth_client.json và cũng chưa sẵn sàng google-auth cho service account.")
    if not creds_path or not os.path.isfile(creds_path):
        raise RuntimeError("Chua chon oauth_client.json hoac service account JSON hop le cho Drive.")
    creds = service_account.Credentials.from_service_account_file(creds_path, scopes=DRIVE_SCOPES)
    session = AuthorizedSession(creds)
    if SSL_CA_BUNDLE:
        session.verify = SSL_CA_BUNDLE
    return session, {"mode": "service_account", "email": "", "label": "Service account"}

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
        root.after(0, lambda: (
            refresh_drive_auth_status_text(),
            drive_import_status_var.set(f"Đã đăng nhập Google Drive: {email or 'thành công'}"),
            messagebox.showinfo("Google Drive", f"Đăng nhập Google thành công.\n{email or ''}".strip())
        ))
    except Exception as e:
        message = str(e).strip() or "Không đăng nhập được Google Drive."
        root.after(0, lambda msg=message: messagebox.showerror("Google Drive", msg))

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

def next_unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while True:
        candidate = f"{base}_{i}{ext}"
        if not os.path.exists(candidate):
            return candidate
        i += 1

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

def download_drive_file(session, file_meta, dest_dir, index):
    os.makedirs(dest_dir, exist_ok=True)
    filename = drive_output_name(file_meta, index)
    dest_path = next_unique_path(os.path.join(dest_dir, filename))
    url = f"https://www.googleapis.com/drive/v3/files/{file_meta['id']}?alt=media&supportsAllDrives=true"
    with drive_api_get(session, url, stream=True) as r, open(dest_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 1024):
            if cancel_flag:
                raise RuntimeError("Đã hủy tải Drive.")
            if chunk:
                f.write(chunk)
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

def download_drive_links(run_after=False, ask_after=False):
    global cancel_flag, drive_video_metadata, drive_rendered_output_dirs
    cancel_flag = False
    started_workflow = False
    links = parse_drive_links(drive_links_text.get("1.0", tk.END))
    if not links:
        messagebox.showwarning("Drive", "Chưa dán link Drive hợp lệ.")
        return
    creds_path = gcs_creds_global_var.get().strip()
    root_dir = drive_download_root_var.get().strip() or os.path.join(BASE_DIR, "drive_downloads")
    try:
        set_ui_for_processing(True)
        progress_status_label.config(text="Drive: Đang kết nối service account...")
        root.update_idletasks()
        session, drive_auth_info = make_drive_session(creds_path, interactive_oauth=True)
        if drive_auth_info.get("mode") == "oauth":
            drive_auth_status_var.set(f"Drive auth: OAuth - {drive_auth_info.get('email') or 'Google'}")
        else:
            drive_auth_status_var.set("Drive auth: Service account")
        os.makedirs(root_dir, exist_ok=True)

        to_download = []
        for link in links:
            file_id, kind = extract_drive_id(link)
            if not file_id:
                raise RuntimeError(f"Link Drive không hợp lệ: {link}")
            meta = get_drive_file_meta(session, file_id)
            if meta.get("mimeType") == "application/vnd.google-apps.folder" or kind == "folder":
                folder_name = sanitize_filename(meta.get("name", file_id))
                progress_status_label.config(text=f"Drive: Quét folder {folder_name}...")
                root.update_idletasks()
                for item in list_drive_folder_files(session, file_id, folder_name):
                    if is_drive_video(item):
                        to_download.append(item)
            elif is_drive_video(meta):
                meta["_rel_path"] = ""
                to_download.append(meta)

        if not to_download:
            raise RuntimeError("Không tìm thấy video trong các link Drive.")

        downloaded = []
        drive_video_metadata = {}
        drive_rendered_output_dirs = []
        for idx, meta in enumerate(to_download, start=1):
            metadata = initial_drive_asset_metadata(meta.get("name", ""))
            dest_dir = os.path.join(root_dir, drive_asset_folder_name(metadata))
            progress_status_label.config(text=f"Drive: Tải {idx}/{len(to_download)} - {meta.get('name','')}")
            root.update_idletasks()
            downloaded_path = download_drive_file(session, meta, dest_dir, idx)
            downloaded.append(downloaded_path)
            metadata["source_path"] = downloaded_path
            drive_video_metadata[path_key(downloaded_path)] = metadata

        import_dirs = []
        for downloaded_path in downloaded:
            parent_dir = os.path.dirname(os.path.abspath(downloaded_path))
            if parent_dir not in import_dirs:
                import_dirs.append(parent_dir)
        imported = import_dirs or [root_dir]
        replace_drive_input_paths(imported)
        drive_review_btn.config(state=(tk.NORMAL if drive_video_metadata else tk.DISABLED))

        if run_after:
            drive_import_status_var.set(
                f"Da tai {len(downloaded)} video. Dang chay resize/upload tu dong."
            )
            progress_status_label.config(
                text=f"Drive: Da tai {len(downloaded)} video, dang chay tu dong."
            )
            set_ui_for_processing(False)
            started_workflow = True
            threading.Thread(target=_main_workflow_worker, daemon=True).start()
            return

        drive_import_status_var.set(
            f"Da tai {len(downloaded)} video. San sang resize."
        )
        progress_status_label.config(
            text=f"Drive: Da tai {len(downloaded)} video, san sang resize."
        )
        set_ui_for_processing(False)
        started_workflow = True
    except Exception as e:
        messagebox.showerror("Drive", str(e))
    finally:
        if not started_workflow:
            set_ui_for_processing(False)

def open_drive_asset_editor(start_after_save=False):
    records = sorted(
        drive_video_metadata.items(),
        key=lambda item: item[1].get("source_name", "").lower(),
    )
    if not records:
        messagebox.showinfo("Drive", "Chưa có video Drive để rà tên.")
        return

    win = tk.Toplevel(root)
    win.title("Rà tên output video Drive")
    win.geometry("1180x560")
    win.minsize(920, 420)
    win.transient(root)
    win.grab_set()

    header = ttk.Frame(win, padding=(16, 14, 16, 8))
    header.pack(fill="x")
    ttk.Label(header, text="Rà tên output video Drive", font=("Segoe UI Semibold", 14)).pack(anchor="w")
    ttk.Label(
        header,
        text="Video cùng 1 link Drive sẽ tự gom 5 video/folder. Tên folder lấy theo video đại diện của mỗi nhóm 5. Folder cuối có thể lẻ.",
        foreground="#626b7a",
    ).pack(anchor="w", pady=(4, 0))

    table = ttk.Frame(win, padding=(16, 4, 16, 6))
    table.pack(fill="both", expand=True)
    headings = ["Video nguồn", "Theme", "Label (gồm Ver / POD)", "Date (YYMMDD)", "Folder output"]
    widths = [30, 18, 32, 14, 40]
    for col, (label, width) in enumerate(zip(headings, widths)):
        table.columnconfigure(col, weight=1 if col in (0, 2, 4) else 0)
        ttk.Label(table, text=label, foreground="#626b7a", width=width).grid(
            row=0, column=col, sticky="w", padx=(0, 8), pady=(0, 6))

    canvas = tk.Canvas(table, borderwidth=0, highlightthickness=0, bg="#ffffff")
    scrollbar = ttk.Scrollbar(table, orient="vertical", command=canvas.yview)
    rows = ttk.Frame(canvas)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.grid(row=1, column=0, columnspan=5, sticky="nsew")
    scrollbar.grid(row=1, column=5, sticky="ns")
    table.rowconfigure(1, weight=1)
    canvas_window = canvas.create_window((0, 0), window=rows, anchor="nw")
    rows.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(canvas_window, width=e.width))

    editable_rows = []
    preview_rows = []
    for row_index, (video_key, metadata) in enumerate(records):
        rows.columnconfigure(0, weight=1)
        rows.columnconfigure(2, weight=1)
        rows.columnconfigure(4, weight=1)
        theme_var = tk.StringVar(value=metadata.get("theme", ""))
        label_var = tk.StringVar(value=metadata.get("label", ""))
        date_var = tk.StringVar(value=metadata.get("date_code", datetime.now().strftime("%y%m%d")))
        preview_var = tk.StringVar()

        ttk.Label(rows, text=metadata.get("source_name", os.path.basename(video_key))).grid(
            row=row_index, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=theme_var, width=18).grid(
            row=row_index, column=1, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=label_var, width=32).grid(
            row=row_index, column=2, sticky="ew", padx=(0, 8), pady=4)
        ttk.Entry(rows, textvariable=date_var, width=12).grid(
            row=row_index, column=3, sticky="ew", padx=(0, 8), pady=4)
        ttk.Label(rows, textvariable=preview_var, foreground="#2563eb").grid(
            row=row_index, column=4, sticky="w", pady=4)
        editable_rows.append((video_key, theme_var, label_var, date_var))
        preview_rows.append({
            "video_key": video_key,
            "metadata": metadata,
            "theme_var": theme_var,
            "label_var": label_var,
            "date_var": date_var,
            "preview_var": preview_var,
        })

    def _normalized_row_values(row):
        return (
            sanitize_filename(row["theme_var"].get().strip()).strip("_ "),
            sanitize_filename(row["label_var"].get().strip()).strip("_ "),
            row["date_var"].get().strip(),
        )

    def _group_rows_key(row):
        return row["metadata"].get("group_key") or row["video_key"]

    def _representative_row(group_rows):
        for row in group_rows:
            if row["metadata"].get("drive_video_id") == row["metadata"].get("group_rep_id"):
                return row
        return group_rows[0]

    def refresh_previews(*_):
        grouped_rows = {}
        for row in preview_rows:
            grouped_rows.setdefault(_group_rows_key(row), []).append(row)
        for group_rows in grouped_rows.values():
            representative = _representative_row(group_rows)
            rep_theme, rep_label, rep_date = _normalized_row_values(representative)
            if len(group_rows) > 1:
                folder_name = drive_asset_folder_name_from_values(rep_date, rep_theme, rep_label)
                for row in group_rows:
                    row["preview_var"].set(folder_name)
            else:
                row = group_rows[0]
                theme, label, date_code = _normalized_row_values(row)
                row["preview_var"].set(drive_asset_folder_name_from_values(date_code, theme, label))

    for row in preview_rows:
        for var in (row["theme_var"], row["label_var"], row["date_var"]):
            var.trace_add("write", refresh_previews)
    refresh_previews()

    actions = ttk.Frame(win, padding=(16, 8, 16, 16))
    actions.pack(fill="x")
    ttk.Label(actions, text="Tên video: Theme_Label_Size_Date.mp4", foreground="#626b7a").pack(side="left")

    def save_rows(and_run=False):
        grouped_rows = {}
        for row in preview_rows:
            grouped_rows.setdefault(_group_rows_key(row), []).append(row)

        folders = set()
        group_folder_map = {}
        for video_key, theme_var, label_var, date_var in editable_rows:
            theme = sanitize_filename(theme_var.get().strip()).strip("_ ")
            label = sanitize_filename(label_var.get().strip()).strip("_ ")
            date_code = date_var.get().strip()
            if not theme or not label:
                messagebox.showerror("Thiếu tên", "Theme và Label không được để trống.", parent=win)
                return
            if not re.fullmatch(r"\d{6}", date_code):
                messagebox.showerror("Sai ngày", "Date phải theo dạng YYMMDD, ví dụ 260527.", parent=win)
                return

        for group_rows in grouped_rows.values():
            representative = _representative_row(group_rows)
            rep_theme, rep_label, rep_date = _normalized_row_values(representative)
            proposed = drive_asset_folder_name_from_values(rep_date, rep_theme, rep_label).lower()
            if proposed in folders:
                messagebox.showerror("Trùng folder", "Hai nhóm video đang có cùng folder output. Hãy đổi Theme hoặc Label của video đại diện.", parent=win)
                return
            folders.add(proposed)
            group_folder_map[_group_rows_key(representative)] = proposed

        for video_key, theme_var, label_var, date_var in editable_rows:
            theme = sanitize_filename(theme_var.get().strip()).strip("_ ")
            label = sanitize_filename(label_var.get().strip()).strip("_ ")
            date_code = date_var.get().strip()
            group_key = drive_video_metadata[video_key].get("group_key") or video_key
            drive_video_metadata[video_key].update({
                "theme": theme,
                "label": label,
                "date_code": date_code,
                "group_folder": group_folder_map.get(group_key, drive_asset_folder_name_from_values(date_code, theme, label).lower()),
            })
        drive_import_status_var.set(f"Đã duyệt tên {len(editable_rows)} video Drive - sẵn sàng render 3 size.")
        win.destroy()
        if and_run:
            threading.Thread(target=_main_workflow_worker, daemon=True).start()

    ttk.Button(actions, text="Đóng", command=win.destroy).pack(side="right", padx=(6, 0))
    ttk.Button(actions, text="Lưu tên", command=lambda: save_rows(False)).pack(side="right", padx=(6, 0))
    primary_text = "Xác nhận & chạy ngay" if start_after_save else "Lưu & Resize / Upload"
    ttk.Button(actions, text=primary_text, style="Primary.TButton",
               command=lambda: save_rows(True)).pack(side="right", padx=(6, 0))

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
        text="Tool se dat folder theo YYMM/YYMMDD/Theme. Ten video se ra theo OS hoac W2W tuy setting hien tai.",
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
    ttk.Label(actions, text="Ten video: Theme_App_Label_NgonNgu_OS_Size_Duration_Date hoac Theme_App_Label_NgonNgu_W2WFlow_Size_Duration_Date.mp4", foreground="#626b7a").pack(side="left")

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
            threading.Thread(target=_main_workflow_worker, daemon=True).start()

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

# ----------------- GCS CORE -----------------
def gcs_upload_blob(bucket_name, source_file_name, destination_blob_name):
    """Upload file lên GCS, đè nếu đã tồn tại."""
    if storage is None:
        raise RuntimeError("Chưa cài 'google-cloud-storage' (pip install google-cloud-storage)")
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(destination_blob_name)
    blob.upload_from_filename(source_file_name, if_generation_match=None)

def _gcs_prefix_exists(bucket_name, prefix):
    """Kiểm tra xem app folder (prefix) có tồn tại trên GCS không."""
    try:
        client = storage.Client()
        bucket = client.bucket(bucket_name)
        blobs = list(bucket.list_blobs(prefix=prefix + "/", max_results=1))
        return len(blobs) > 0
    except Exception:
        return False

def _iter_files_recursive(folder):
    for dirpath, _, filenames in os.walk(folder):
        for filename in filenames:
            yield os.path.join(dirpath, filename)

def _make_gcs_prefix(app_tag: str):
    return (app_tag or "uploads").strip()

def upload_output_to_gcs(output_root: str, app_tag: str, bucket_name: str,
                          creds_json_path: str = "", on_progress=None,
                          allowed_subfolders=None):
    if creds_json_path:
        p = os.path.abspath(os.path.expanduser(creds_json_path))
        if not os.path.isfile(p):
            raise RuntimeError(f"Không thấy file JSON credentials:\n{p}")
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = p

    subfolders = [d for d in (allowed_subfolders or []) if os.path.isdir(d)]
    if not subfolders: raise RuntimeError("Không có thư mục để tải lên GCS.")

    # app_tag chính là đường dẫn đích (Prefix)
    prefix = _make_gcs_prefix(app_tag) 
    
    # Kiểm tra app folder có tồn tại trên NMS/Cloud không
    if not _gcs_prefix_exists(bucket_name, prefix):
        print(f"[GCS SKIP] App '{prefix}' không tồn tại trên cloud → bỏ qua.")
        return []
    
    total_files = sum(len(list(_iter_files_recursive(d))) for d in subfolders)
    done = 0
    links = []

    for sub_path in subfolders:
        topname = os.path.basename(sub_path)
        for fpath in _iter_files_recursive(sub_path):
            rel = os.path.relpath(fpath, output_root).replace("\\", "/")
            blob_name = f"{prefix}/{rel}"
            gcs_upload_blob(bucket_name, fpath, blob_name)
            done += 1
            if on_progress: on_progress(done, total_files, rel)
        sub_root = f"{prefix}/{topname}"
        links.append(f"https://console.cloud.google.com/storage/browser/{bucket_name}/{sub_root}?project=_")
    return links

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

def set_ui_for_processing(is_processing):
    state = tk.DISABLED if is_processing else tk.NORMAL
    cancel_state = tk.NORMAL if is_processing else tk.DISABLED
    for btn in [process_btn, save_btn, paste_inputs_btn, suggest_out_btn, copy_all_unc_btn, copy_all_gcs_btn, gcs_retry_btn, gcs_direct_btn, drive_download_btn, drive_download_run_btn]:
        btn.config(state=state)
    drive_review_btn.config(state=(tk.DISABLED if is_processing or not drive_video_metadata else tk.NORMAL))
    cancel_btn.config(state=cancel_state)
    skip_btn.config(state=cancel_state)
    if is_processing: progress_bar.start(10)
    else: progress_bar.stop(); progress_bar['value'] = 0

def process_videos_func():
    global cancel_flag, skip_current_flag, current_ffmpeg_process, drive_rendered_output_dirs
    output_folder = output_var.get()
    mode = mode_var.get()
    roots = input_dirs[:] if input_dirs else []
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
        messagebox.showerror("Lỗi", "Chưa chọn thư mục Input!"); return False
    if not output_folder:
        messagebox.showerror("Lỗi", "Chưa chọn Output!"); return False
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
            if not os.path.isdir(root_dir): continue
            for dirpath, _, filenames in os.walk(root_dir):
                for filename in filenames:
                    if not should_skip_input_video_file(dirpath, filename):
                        files.append(os.path.join(dirpath, filename))
                        file_roots.append(root_dir)

    if not files:
        messagebox.showinfo("Thông báo", "Không có video trong các thư mục Input."); return False

    qual_preset, qual_crf = "ultrafast", "23"
    bg = bg_option_var.get()
    standard_sizes = sizes_for_mode(mode)
    ops = sum(len(standard_sizes) for _path in files)
    done = 0
    drive_rendered_output_dirs = []

    for idx, path in enumerate(files):
        if cancel_flag: break
        
        duration_sec = get_video_duration(path)
        dur_suffix = f"_{duration_sec}s" if duration_sec > 0 else ""
        
        base = os.path.splitext(os.path.basename(path))[0]
        this_root = file_roots[idx]
        rel_in_root = os.path.relpath(path, this_root)
        top_name = os.path.basename(this_root.rstrip("/\\"))
        rel_dir = os.path.dirname(rel_in_root)
        drive_metadata = drive_video_metadata.get(path_key(path))
        local_structured_metadata = infer_structured_asset_metadata(path) if not drive_metadata else None
        active_metadata = drive_metadata or local_structured_metadata
        current_sizes = standard_sizes
        if drive_metadata and (not drive_metadata.get("theme") or not drive_metadata.get("label")):
            messagebox.showerror("Drive", f"Video chưa có Theme / Label:\n{drive_metadata.get('source_name', base)}")
            return False

        if drive_metadata and duration_sec <= 0:
            messagebox.showerror("Drive", f"Khong doc duoc so giay video:\n{drive_metadata.get('source_name', base)}")
            return False

        if local_structured_metadata and duration_sec <= 0:
            messagebox.showerror("Drive", f"Khong doc duoc so giay video:\n{local_structured_metadata.get('source_name', base)}")
            return False

        if local_structured_metadata and (
            not local_structured_metadata.get("theme")
            or not local_structured_metadata.get("app_code")
            or not local_structured_metadata.get("label")
            or not local_structured_metadata.get("language")
        ):
            local_structured_metadata = None

        for suf, dims in current_sizes:
            if cancel_flag: break
            if skip_current_flag:
                progress_status_label.config(text=f"Bỏ qua: {base}{suf}")
                root.update_idletasks(); skip_current(False); continue

            done += 1
            w,h = dims.split(":")
            if active_metadata:
                final_output_dir = os.path.join(output_folder, drive_asset_folder_name(active_metadata))
                out_filename = drive_asset_file_name(active_metadata, suf, duration_sec)
                if final_output_dir not in drive_rendered_output_dirs:
                    drive_rendered_output_dirs.append(final_output_dir)
            else:
                final_output_dir = os.path.join(output_folder, top_name, rel_dir)
                out_filename = f"{base}{suf}{dur_suffix}.mp4"
            os.makedirs(final_output_dir, exist_ok=True)
            out = os.path.join(final_output_dir, out_filename)
            progress_name = os.path.splitext(out_filename)[0]
            progress_status_label.config(text=f"Resize {progress_name} ({done}/{ops})")

            cmd = [FFMPEG_EXE,"-y","-hide_banner","-loglevel","error","-i",path]
            v = ["-c:v","libx264","-preset",qual_preset,"-crf",qual_crf,"-pix_fmt","yuv420p"]
            a = ["-c:a","aac","-ar","44100","-b:a","128k"]

            if bg=="color":
                color = color_value.get()
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={color},setsar=1,format=yuv420p"
                cmd += ["-vf",vf,*v,*a,"-map","0:v:0","-map","0:a?",out]
            elif bg=="blur":
                blur = blur_value.get()
                fc = (f"[0:v]split=2[fg][bg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
                      f"crop={w}:{h},gblur=sigma={blur}[b];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[f];"
                      f"[b][f]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]")
                cmd += ["-filter_complex",fc,"-map","[v]","-map","0:a?",*v,*a,out]
            elif bg=="scale_fill":
                vf = f"scale={w}:-1,crop={w}:{h},setsar=1,format=yuv420p"
                cmd += ["-vf",vf,*v,*a,"-map","0:v:0","-map","0:a?",out]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,format=yuv420p"
                cmd += ["-vf",vf,*v,*a,"-map","0:v:0","-map","0:a?",out]

            try:
                current_ffmpeg_process = subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW,
                                                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                while current_ffmpeg_process.poll() is None:
                    if cancel_flag:
                        current_ffmpeg_process.terminate(); current_ffmpeg_process.wait(); break
                    if skip_current_flag:
                        current_ffmpeg_process.terminate(); current_ffmpeg_process.wait()
                        progress_status_label.config(text=f"Bỏ qua: {base}{suf}")
                        root.update_idletasks(); skip_current(False); break
                    root.update_idletasks(); time.sleep(0.1)

                if current_ffmpeg_process.returncode != 0 and not cancel_flag and not skip_current_flag:
                    _, stderr = current_ffmpeg_process.communicate()
                    err = compact_error_text(stderr.decode("utf-8", "ignore"))
                    messagebox.showerror(
                        "FFmpeg",
                        "Không thể resize video.\n\n"
                        f"Input:\n{path}\n\n"
                        f"Output:\n{out}\n\n"
                        f"Lỗi ffmpeg:\n{err or '(không có stderr)'}\n\n"
                        f"{ffmpeg_path_hint()}"
                    )
                    return False

                if (cancel_flag or skip_current_flag) and os.path.exists(out):
                    try: os.remove(out)
                    except: pass

            except Exception as e:
                messagebox.showerror(
                    "FFmpeg",
                    "Không thể bắt đầu FFmpeg.\n\n"
                    f"Input:\n{path}\n\n"
                    f"Output:\n{out}\n\n"
                    f"Lỗi:\n{e}\n\n"
                    f"{ffmpeg_path_hint()}"
                )
                return False
    return not cancel_flag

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

def _main_workflow_worker():
    global internal_unc_links, cloud_console_links, cancel_flag
    cancel_flag = False
    internal_unc_links, cloud_console_links = [], []
    upload_warnings = []
    clear_link_widgets()
    set_ui_for_processing(True)

    progress_status_label.config(text="Đang resize video...")
    if not process_videos_func():
        if cancel_flag:
            progress_status_label.config(text="Đã hủy!"); messagebox.showwarning("Đã hủy","Quá trình đã bị hủy.")
        set_ui_for_processing(False); return

    selected_apps = get_selected_apps()
    if not selected_apps:
        messagebox.showerror("App", "Chưa chọn App."); set_ui_for_processing(False); return

    src_folder = output_var.get()
    subfolders_to_copy = _current_output_subfolders(src_folder)

    creds_json = gcs_creds_global_var.get().strip() if use_gcs_var.get() else ""
    for app_idx, tag in enumerate(selected_apps):
        if cancel_flag: break
        app_cfg = custom_links.get(tag, {})
        internal_dest_root = (app_cfg.get("folder") or "").strip()

        # Step 2a: Copy nội bộ (UNC)
        progress_status_label.config(text=f"App [{app_idx+1}/{len(selected_apps)}] {tag}: Copy nội bộ…"); root.update_idletasks()
        try:
            if internal_dest_root and subfolders_to_copy:
                for source_path in subfolders_to_copy:
                    rel_path = os.path.relpath(source_path, src_folder)
                    destination_path = os.path.join(internal_dest_root, rel_path)
                    os.makedirs(os.path.dirname(destination_path), exist_ok=True)
                    shutil.copytree(source_path, destination_path, dirs_exist_ok=True)
                    internal_unc_links.append(destination_path)
        except Exception as e:
            messagebox.showerror("UNC", f"[{tag}] Không thể copy nội bộ:\n{e}")

        # Step 2b: Upload GCS (Meta + Google nếu bật)
        if use_gcs_var.get() and subfolders_to_copy:
            streams = []
            if use_meta_var.get():
                mb = gcs_streams_map.get("Meta", "").strip()
                if mb: streams.append(("Meta", mb, tag))
            if use_google_var.get():
                gb = gcs_streams_map.get("Google", "").strip()
                if gb:
                    parent = gcs_google_parent_var.get().strip() or "Application Tools T1"
                    streams.append(("Google", gb, f"{parent}/{tag}"))

            for sn, bucket, path_tag in streams:
                if cancel_flag: break
                progress_status_label.config(text=f"App [{app_idx+1}/{len(selected_apps)}] {tag}: GCS {sn}…"); root.update_idletasks()
                def _on_prog(done, total, rel, _sn=sn):
                    short = os.path.basename(rel)[:40]
                    progress_status_label.config(text=f"GCS {_sn}: {short}")
                    upload_count_label.config(text=f"{done}/{total}")
                    root.update_idletasks()
                try:
                    links = upload_output_to_gcs(
                        output_root=src_folder, app_tag=path_tag,
                        bucket_name=bucket, creds_json_path=creds_json,
                        on_progress=_on_prog, allowed_subfolders=subfolders_to_copy)
                    cloud_console_links.extend(links)
                except Exception as e:
                    upload_warnings.append(f"[{tag}/{sn}] {e}")
                    progress_status_label.config(text=f"Bỏ qua upload {sn} cho {tag}")
                    upload_count_label.config(text="")
                    root.update_idletasks()

    # Display results
    _display_link_results()

    set_ui_for_processing(False)
    if upload_warnings:
        progress_status_label.config(text="Hoàn tất resize, có bỏ qua upload cloud.")
        summary = "\n".join(upload_warnings[:12])
        if len(upload_warnings) > 12:
            summary += f"\n... và {len(upload_warnings) - 12} lỗi upload khác."
        messagebox.showwarning("Hoàn tất có cảnh báo", f"Resize đã xong. Một số upload cloud bị bỏ qua:\n\n{summary}")
    else:
        progress_status_label.config(text="Hoàn tất!")
        messagebox.showinfo("Thành công", "Quy trình đã hoàn tất.")

def _display_link_results():
    """Hiển thị kết quả links phân nhóm trên panel kết quả."""
    clear_link_widgets()
    row_idx = 0
    if internal_unc_links:
        unc_group = ttk.LabelFrame(results_canvas_frame, text="📁 UNC nội bộ")
        unc_group.grid(row=row_idx, column=0, sticky="ew", pady=4); row_idx += 1
        link_widgets.append(unc_group)
        for unc in internal_unc_links:
            row = ttk.Frame(unc_group); row.pack(fill="x", pady=1)
            ttk.Label(row, text=os.path.basename(unc) + ":").pack(side="left")
            ent = ttk.Entry(row); ent.insert(0, unc); ent.config(state="readonly"); ent.pack(side="left", fill="x", expand=True, padx=6)
            ttk.Button(row, text="Copy", command=lambda l=unc: copy_to_clipboard(l)).pack(side="left")

    # Group GCS links by bucket
    meta_links = [l for l in cloud_console_links if "meta" in l.lower()]
    other_links = [l for l in cloud_console_links if "meta" not in l.lower()]
    for label, links in [("📦 Meta NMS", meta_links), ("📺 Google GCS", other_links)]:
        if links:
            grp = ttk.LabelFrame(results_canvas_frame, text=label)
            grp.grid(row=row_idx, column=0, sticky="ew", pady=4); row_idx += 1
            link_widgets.append(grp)
            for http_link in links:
                row = ttk.Frame(grp); row.pack(fill="x", pady=1)
                ttk.Label(row, text=http_link.rstrip('/').split('/')[-1].split('?')[0] + ":").pack(side="left")
                ent = ttk.Entry(row); ent.insert(0, http_link); ent.config(state="readonly"); ent.pack(side="left", fill="x", expand=True, padx=6)
                ttk.Button(row, text="Copy", command=lambda l=http_link: copy_to_clipboard(l)).pack(side="left")

def process_videos_func():
    global cancel_flag, skip_current_flag, current_ffmpeg_process, drive_rendered_output_dirs
    output_folder = output_var.get()
    mode = mode_var.get()
    roots = input_dirs[:] if input_dirs else []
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

        for suf, dims in standard_sizes:
            if cancel_flag:
                break
            if skip_current_flag:
                progress_status_label.config(text=f"Bo qua: {base}{suf}")
                root.update_idletasks()
                skip_current(False)
                continue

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
            out = os.path.join(final_output_dir, out_filename)
            progress_name = os.path.splitext(out_filename)[0]
            progress_status_label.config(text=f"Resize {progress_name} ({done}/{ops})")

            cmd = [FFMPEG_EXE, "-y", "-hide_banner", "-loglevel", "error", "-i", path]
            v = ["-c:v", "libx264", "-preset", qual_preset, "-crf", qual_crf, "-pix_fmt", "yuv420p"]
            a = ["-c:a", "aac", "-ar", "44100", "-b:a", "128k"]

            if bg == "color":
                color = color_value.get()
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={color},setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", out]
            elif bg == "blur":
                blur = blur_value.get()
                fc = (
                    f"[0:v]split=2[fg][bg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
                    f"crop={w}:{h},gblur=sigma={blur}[b];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[f];"
                    f"[b][f]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
                )
                cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?", *v, *a, out]
            elif bg == "scale_fill":
                vf = f"scale={w}:-1,crop={w}:{h},setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", out]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,format=yuv420p"
                cmd += ["-vf", vf, *v, *a, "-map", "0:v:0", "-map", "0:a?", out]

            try:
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
                        progress_status_label.config(text=f"Bo qua: {base}{suf}")
                        root.update_idletasks()
                        skip_current(False)
                        break
                    root.update_idletasks()
                    time.sleep(0.1)

                if current_ffmpeg_process.returncode != 0 and not cancel_flag and not skip_current_flag:
                    _, stderr = current_ffmpeg_process.communicate()
                    err = compact_error_text(stderr.decode("utf-8", "ignore"))
                    messagebox.showerror(
                        "FFmpeg",
                        "Không thể resize video.\n\n"
                        f"Input:\n{path}\n\n"
                        f"Output:\n{out}\n\n"
                        f"Lỗi ffmpeg:\n{err or '(không có stderr)'}\n\n"
                        f"{ffmpeg_path_hint()}"
                    )
                    return False

                if (cancel_flag or skip_current_flag) and os.path.exists(out):
                    try:
                        os.remove(out)
                    except Exception:
                        pass

            except Exception as e:
                messagebox.showerror(
                    "FFmpeg",
                    "Không thể bắt đầu FFmpeg.\n\n"
                    f"Input:\n{path}\n\n"
                    f"Output:\n{out}\n\n"
                    f"Lỗi:\n{e}\n\n"
                    f"{ffmpeg_path_hint()}"
                )
                return False
    return not cancel_flag

def _display_link_results():
    clear_link_widgets()
    row_idx = 0
    if internal_unc_links:
        local_group = ttk.LabelFrame(results_canvas_frame, text="Drive local")
        local_group.grid(row=row_idx, column=0, sticky="ew", pady=4)
        row_idx += 1
        link_widgets.append(local_group)
        for local_path in internal_unc_links:
            row = ttk.Frame(local_group)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text=os.path.basename(local_path) + ":").pack(side="left")
            ent = ttk.Entry(row)
            ent.insert(0, local_path)
            ent.config(state="readonly")
            ent.pack(side="left", fill="x", expand=True, padx=6)
            ttk.Button(row, text="Copy", command=lambda l=local_path: copy_to_clipboard(l)).pack(side="left")

    meta_links = [l for l in cloud_console_links if "meta" in l.lower()]
    other_links = [l for l in cloud_console_links if "meta" not in l.lower()]
    for label, links in [("Meta NMS", meta_links), ("Google GCS", other_links)]:
        if links:
            grp = ttk.LabelFrame(results_canvas_frame, text=label)
            grp.grid(row=row_idx, column=0, sticky="ew", pady=4)
            row_idx += 1
            link_widgets.append(grp)
            for http_link in links:
                row = ttk.Frame(grp)
                row.pack(fill="x", pady=1)
                ttk.Label(row, text=http_link.rstrip("/").split("/")[-1].split("?")[0] + ":").pack(side="left")
                ent = ttk.Entry(row)
                ent.insert(0, http_link)
                ent.config(state="readonly")
                ent.pack(side="left", fill="x", expand=True, padx=6)
                ttk.Button(row, text="Copy", command=lambda l=http_link: copy_to_clipboard(l)).pack(side="left")

def _main_workflow_worker():
    global internal_unc_links, cloud_console_links, cancel_flag
    cancel_flag = False
    internal_unc_links, cloud_console_links = [], []
    upload_warnings = []
    clear_link_widgets()
    set_ui_for_processing(True)

    progress_status_label.config(text="Dang resize video...")
    if not process_videos_func():
        if cancel_flag:
            progress_status_label.config(text="Da huy!")
            messagebox.showwarning("Da huy", "Qua trinh da bi huy.")
        set_ui_for_processing(False)
        return

    selected_apps = get_selected_apps()
    if not selected_apps:
        messagebox.showerror("App", "Chua chon App.")
        set_ui_for_processing(False)
        return

    src_folder = output_var.get()
    subfolders_to_copy = _current_output_subfolders(src_folder)
    creds_json = gcs_creds_global_var.get().strip() if use_gcs_var.get() else ""

    for app_idx, tag in enumerate(selected_apps):
        if cancel_flag:
            break
        app_cfg = custom_links.get(tag, {})
        internal_dest_root = (app_cfg.get("folder") or "").strip()

        progress_status_label.config(text=f"App [{app_idx+1}/{len(selected_apps)}] {tag}: Copy drive local...")
        root.update_idletasks()
        try:
            if internal_dest_root and subfolders_to_copy:
                for source_path in subfolders_to_copy:
                    rel_path = os.path.relpath(source_path, src_folder)
                    destination_path = os.path.join(internal_dest_root, rel_path)
                    os.makedirs(os.path.dirname(destination_path), exist_ok=True)
                    shutil.copytree(source_path, destination_path, dirs_exist_ok=True)
                    internal_unc_links.append(destination_path)
        except Exception as e:
            messagebox.showerror("Drive local", f"[{tag}] Không thể copy vào drive local:\n{e}")

        if use_gcs_var.get() and subfolders_to_copy:
            streams = []
            if use_meta_var.get():
                meta_bucket = gcs_streams_map.get("Meta", "").strip()
                if meta_bucket:
                    streams.append(("Meta", meta_bucket, tag))
            if use_google_var.get():
                google_bucket = gcs_streams_map.get("Google", "").strip()
                if google_bucket:
                    parent = gcs_google_parent_var.get().strip() or "Application Review"
                    streams.append(("Google", google_bucket, f"{parent}/{tag}"))

            for stream_name, bucket, path_tag in streams:
                if cancel_flag:
                    break
                progress_status_label.config(text=f"App [{app_idx+1}/{len(selected_apps)}] {tag}: GCS {stream_name}...")
                root.update_idletasks()

                def _on_prog(done, total, rel, _sn=stream_name):
                    short = os.path.basename(rel)[:40]
                    progress_status_label.config(text=f"GCS {_sn}: {short}")
                    upload_count_label.config(text=f"{done}/{total}")
                    root.update_idletasks()

                try:
                    links = upload_output_to_gcs(
                        output_root=src_folder,
                        app_tag=path_tag,
                        bucket_name=bucket,
                        creds_json_path=creds_json,
                        on_progress=_on_prog,
                        allowed_subfolders=subfolders_to_copy,
                    )
                    cloud_console_links.extend(links)
                except Exception as e:
                    upload_warnings.append(f"[{tag}/{stream_name}] {e}")
                    progress_status_label.config(text=f"Bo qua upload {stream_name} cho {tag}")
                    upload_count_label.config(text="")
                    root.update_idletasks()

    _display_link_results()
    set_ui_for_processing(False)
    if upload_warnings:
        progress_status_label.config(text="Hoan tat resize, co bo qua upload cloud.")
        summary = "\n".join(upload_warnings[:12])
        if len(upload_warnings) > 12:
            summary += f"\n... va {len(upload_warnings) - 12} loi upload khac."
        messagebox.showwarning("Hoan tat co canh bao", f"Resize da xong. Mot so upload cloud bi bo qua:\n\n{summary}")
    else:
        progress_status_label.config(text="Hoan tat!")
        messagebox.showinfo("Thanh cong", "Quy trinh da hoan tat.")

def test_unc():
    tag = move_custom_link_var.get()
    rootp = (custom_links.get(tag) or {}).get("folder", "").strip()
    if not rootp:
        messagebox.showwarning("Drive local", "App chưa có đường dẫn drive local.")
        return
    try:
        os.makedirs(rootp, exist_ok=True)
        testfile = os.path.join(rootp, ".permcheck.tmp")
        with open(testfile, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(testfile)
        messagebox.showinfo("Drive local", "Quyền ghi/đọc OK")
    except Exception as e:
        messagebox.showerror("Drive local", f"Không ghi/đọc được:\n{e}")

# ----------------- RETRY GCS UPLOAD -----------------
def retry_gcs_upload_worker():
    global cancel_flag, cloud_console_links
    cancel_flag = False
    upload_warnings = []
    if not use_gcs_var.get():
        messagebox.showwarning("Lỗi", "Chưa tích 'Dùng GCS'."); return
    src_folder = output_var.get()
    if not src_folder or not os.path.exists(src_folder):
        messagebox.showerror("Lỗi", "Thư mục Output không tồn tại."); return
    if not input_dirs:
        messagebox.showwarning("Lỗi", "Input trống."); return

    selected_apps = get_selected_apps()
    if not selected_apps:
        messagebox.showerror("App", "Chưa chọn App."); return

    creds = gcs_creds_global_var.get().strip()
    set_ui_for_processing(True)

    subfolders = _current_output_subfolders(src_folder)
    if not subfolders:
        messagebox.showinfo("Thông báo", "Không tìm thấy thư mục con nào trong Output khớp Input.")
        set_ui_for_processing(False); return

    try:
        for ai, tag in enumerate(selected_apps):
            if cancel_flag: break
            streams = []
            if use_meta_var.get():
                mb = gcs_streams_map.get("Meta","").strip()
                if mb: streams.append(("Meta", mb, tag))
            if use_google_var.get():
                gb = gcs_streams_map.get("Google","").strip()
                if gb:
                    p = gcs_google_parent_var.get().strip() or "Application Tools T1"
                    streams.append(("Google", gb, f"{p}/{tag}"))
            for sn, bk, pt in streams:
                if cancel_flag: break
                progress_status_label.config(text=f"Re-up [{ai+1}/{len(selected_apps)}] {tag}: {sn}…"); root.update_idletasks()
                def _p(d,t,r, _s=sn):
                    short = os.path.basename(r)[:40]
                    progress_status_label.config(text=f"Re-up {_s}: {short}")
                    upload_count_label.config(text=f"{d}/{t}")
                    root.update_idletasks()
                try:
                    lnk = upload_output_to_gcs(output_root=src_folder, app_tag=pt, bucket_name=bk,
                                                creds_json_path=creds, on_progress=_p, allowed_subfolders=subfolders)
                    if lnk: cloud_console_links.extend(lnk)
                except Exception as e:
                    upload_warnings.append(f"[{tag}/{sn}] {e}")
                    progress_status_label.config(text=f"Bỏ qua re-upload {sn} cho {tag}")
                    upload_count_label.config(text="")
                    root.update_idletasks()
        _display_link_results()
        if upload_warnings:
            summary = "\n".join(upload_warnings[:12])
            if len(upload_warnings) > 12:
                summary += f"\n... và {len(upload_warnings) - 12} lỗi upload khác."
            messagebox.showwarning("GCS", f"Re-upload đã chạy xong, một số mục bị bỏ qua:\n\n{summary}")
        else:
            messagebox.showinfo("OK", "Re-upload thành công!")
    finally:
        set_ui_for_processing(False); progress_status_label.config(text="Sẵn sàng"); upload_count_label.config(text="")

# ----------------- DIRECT UPLOAD WORKER -----------------
def direct_upload_gcs_worker():
    global cancel_flag, cloud_console_links
    cancel_flag = False
    upload_warnings = []
    if not use_gcs_var.get():
        messagebox.showwarning("Lỗi", "Chưa tích 'Dùng GCS'."); return
    if not input_dirs:
        messagebox.showwarning("Lỗi", "Input trống."); return

    selected_apps = get_selected_apps()
    if not selected_apps:
        messagebox.showerror("App", "Chưa chọn App."); return

    creds = gcs_creds_global_var.get().strip()
    set_ui_for_processing(True)
    progress_status_label.config(text="Direct Upload...")

    try:
        for ai, tag in enumerate(selected_apps):
            if cancel_flag: break
            streams = []
            if use_meta_var.get():
                mb = gcs_streams_map.get("Meta","").strip()
                if mb: streams.append(("Meta", mb, tag))
            if use_google_var.get():
                gb = gcs_streams_map.get("Google","").strip()
                if gb:
                    p = gcs_google_parent_var.get().strip() or "Application Tools T1"
                    streams.append(("Google", gb, f"{p}/{tag}"))
            for sn, bk, pfx in streams:
                if cancel_flag: break
                for fp in input_dirs:
                    if not os.path.isdir(fp): continue
                    fn = os.path.basename(fp.rstrip("/\\"))
                    rfu = os.path.dirname(fp)
                    progress_status_label.config(text=f"Direct {sn} [{tag}]: {fn}…"); root.update_idletasks()
                    def _p(d,t,r, _f=fn, _s=sn):
                        short = os.path.basename(r)[:40]
                        progress_status_label.config(text=f"Up {_s} [{_f}]: {short}")
                        upload_count_label.config(text=f"{d}/{t}")
                        root.update_idletasks()
                    try:
                        lnk = upload_output_to_gcs(output_root=rfu, app_tag=pfx, bucket_name=bk,
                                                    creds_json_path=creds, on_progress=_p, allowed_subfolders=[fp])
                        if lnk: cloud_console_links.extend(lnk)
                    except Exception as e:
                        upload_warnings.append(f"[{tag}/{sn}/{fn}] {e}")
                        progress_status_label.config(text=f"Bỏ qua direct upload {sn} cho {fn}")
                        upload_count_label.config(text="")
                        root.update_idletasks()
        _display_link_results()
        if upload_warnings:
            summary = "\n".join(upload_warnings[:12])
            if len(upload_warnings) > 12:
                summary += f"\n... và {len(upload_warnings) - 12} lỗi upload khác."
            messagebox.showwarning("GCS", f"Upload đã chạy xong, một số mục bị bỏ qua:\n\n{summary}")
        else:
            messagebox.showinfo("OK", f"Upload {len(input_dirs)} folder xong!")
    finally:
        set_ui_for_processing(False); progress_status_label.config(text="Sẵn sàng"); upload_count_label.config(text="")

# ----------------- TEST BUTTONS -----------------
def test_asana():
    pat = main_asana_pat_var.get().strip()
    if not pat: messagebox.showwarning("Asana", "Chưa nhập PAT."); return
    try:
        _ = _asana_get(pat, "https://app.asana.com/api/1.0/workspaces")
        messagebox.showinfo("Asana", "PAT hợp lệ • Kết nối OK")
    except Exception as e:
        messagebox.showerror("Asana", f"Kết nối thất bại:\n{e}")

def test_gcs():
    try:
        bucket = gcs_bucket_active_var.get().strip()
        cred = gcs_creds_global_var.get().strip()
        if not bucket: messagebox.showwarning("GCS","Chưa nhập Bucket"); return
        _ = upload_output_to_gcs(output_root=os.getcwd(), app_tag="test", bucket_name=bucket,
                                 creds_json_path=cred, allowed_subfolders=[])
    except RuntimeError as e:
        if "Không có thư mục" in str(e):
            messagebox.showinfo("GCS",f"Credentials OK • Bucket '{bucket}' hợp lệ")
        else:
            messagebox.showerror("GCS", str(e))
    except Exception as e:
        messagebox.showerror("GCS", f"Thất bại:\n{e}")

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
def open_channel_manager():
    win = tk.Toplevel(root)
    win.title("Quản lý Kênh (GCS Google Parent)")
    win.geometry("400x350")
    win.transient(root)
    win.grab_set()

    padding = ttk.Frame(win, padding=10)
    padding.pack(fill="both", expand=True)

    # Listbox
    listbox = tk.Listbox(padding, height=10)
    listbox.pack(fill="both", expand=True, pady=(0, 5))
    
    # Populate listbox
    for ch in current_google_channels:
        listbox.insert(tk.END, ch)

    # Entry to add new
    row_add = ttk.Frame(padding)
    row_add.pack(fill="x", pady=5)
    new_channel_var = tk.StringVar()
    entry = ttk.Entry(row_add, textvariable=new_channel_var)
    entry.pack(side="left", fill="x", expand=True)
    
    def add_channel():
        val = new_channel_var.get().strip()
        if val and val not in current_google_channels:
            current_google_channels.append(val)
            listbox.insert(tk.END, val)
            new_channel_var.set("")
            mark_dirty()
            # Update combobox immediately
            gcs_parent_combo['values'] = current_google_channels
            gcs_google_parent_var.set(val)

    def del_channel():
        sel = listbox.curselection()
        if not sel: return
        val = listbox.get(sel)
        if messagebox.askyesno("Xoá", f"Xoá kênh '{val}'?", parent=win):
            current_google_channels.remove(val)
            listbox.delete(sel)
            mark_dirty()
            # Update combobox
            gcs_parent_combo['values'] = current_google_channels
            if gcs_google_parent_var.get() == val:
                gcs_google_parent_var.set("")

    ttk.Button(row_add, text="Thêm", command=add_channel).pack(side="left", padx=(5,0))
    ttk.Button(padding, text="Xoá Kênh Chọn", command=del_channel).pack(fill="x")
    ttk.Button(padding, text="Đóng", command=win.destroy).pack(fill="x", pady=(10,0))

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
    
    threading.Thread(target=_fetch_and_populate_tasks, daemon=True).start()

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
root.title("Auto Resize & Upload - Local Drive / NMS / Google")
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

gcs_stream_selection_var = tk.StringVar(value="Meta")
gcs_bucket_active_var = tk.StringVar()
gcs_creds_global_var  = tk.StringVar()
use_asana_var         = tk.BooleanVar()
use_gcs_var           = tk.BooleanVar()
use_meta_var          = tk.BooleanVar(value=True)
use_google_var        = tk.BooleanVar(value=False)
gcs_google_parent_var = tk.StringVar(value="Application Tools T1")
drive_download_root_var = tk.StringVar()
drive_auto_rename_var = tk.BooleanVar(value=False)
drive_oauth_client_var = tk.StringVar()
drive_auth_status_var = tk.StringVar(value="Drive auth: Chưa có oauth_client.json")
drive_import_status_var = tk.StringVar(value="Dan nhieu link Drive; tai xong ra Theme / App / Label / Ngon ngu truoc khi render.")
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
gcs_creds_global_var.set(config.get("gcs_credentials_global",""))
use_asana_var.set(False)
use_gcs_var.set(False)
use_meta_var.set(config.get("use_meta", True))
use_google_var.set(config.get("use_google", False))
main_asana_pat_var.set(config.get("asana_pat_main", ""))
gcs_google_parent_var.set(config.get("gcs_google_parent_folder", "Application Tools T1"))
drive_download_root_var.set(config.get("drive_download_root", os.path.join(BASE_DIR, "drive_downloads")))
drive_auto_rename_var.set(config.get("drive_auto_rename", False))
drive_oauth_client_var.set(config.get("drive_oauth_client_file", os.path.join(BASE_DIR, "oauth_client.json")))
output_naming_mode_var.set(str(config.get("output_naming_mode", "OS")).strip().upper() or "OS")
w2w_flow_name_var.set(config.get("w2w_flow_name", ""))
_selected_app_set.update(config.get("selected_apps", []))

# Init GCS Stream Bucket (Default Meta)
gcs_bucket_active_var.set(gcs_streams_map.get("Meta", ""))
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
ttk.Label(summary, text="Auto Resize & Upload", style="Title.TLabel").pack(anchor="w")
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
f1 = ttk.LabelFrame(left_col, text="1. Nguồn video và thư mục đầu ra", padding=12)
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

drive_box = ttk.LabelFrame(f1, text="Google Drive - nhập folder hoặc file video", padding=10)
drive_box.grid(row=0, column=0, columnspan=2, sticky="ew")
drive_box.columnconfigure(0, weight=1)
drive_links_text = tk.Text(drive_box, height=2, wrap="none", font=("Segoe UI", 9),
                           bg="#f1f4fb", fg="#171b24", insertbackground="#171b24",
                           highlightthickness=1, highlightbackground="#d7deea", relief="flat")
drive_links_text.grid(row=0, column=0, columnspan=4, sticky="ew")
drive_oauth_row = ttk.Frame(drive_box)
drive_oauth_row.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(6,0))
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
    command=lambda: threading.Thread(target=drive_oauth_login_worker, daemon=True).start()
).grid(row=0, column=3, padx=(4,4))
ttk.Button(drive_oauth_row, text="Đăng xuất", command=drive_oauth_logout).grid(row=0, column=4)
ttk.Label(drive_oauth_row, textvariable=drive_auth_status_var, foreground="#2563eb").grid(
    row=1, column=0, columnspan=5, sticky="w", pady=(4,0)
)
drive_opts = ttk.Frame(drive_box)
drive_opts.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6,0))
drive_opts.columnconfigure(1, weight=1)
ttk.Label(drive_opts, text="Lưu file tải về:").grid(row=0, column=0, sticky="w")
ttk.Entry(drive_opts, textvariable=drive_download_root_var).grid(row=0, column=1, sticky="ew", padx=4)
ttk.Button(drive_opts, text="Chọn...", command=lambda: drive_download_root_var.set(filedialog.askdirectory() or drive_download_root_var.get())).grid(row=0, column=2)
ttk.Checkbutton(drive_opts, text="Đổi tên theo format", variable=drive_auto_rename_var, command=mark_dirty).grid(row=0, column=3, padx=(8,0))
drive_btns = ttk.Frame(drive_box)
drive_btns.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6,0))
drive_btns.columnconfigure(0, weight=1); drive_btns.columnconfigure(1, weight=1)
drive_download_btn = ttk.Button(drive_btns, text="Chi tai ve", command=lambda: threading.Thread(target=lambda: download_drive_links(False, True), daemon=True).start())
drive_download_btn.grid(row=0, column=0, sticky="ew", padx=(0,2))
drive_download_run_btn = ttk.Button(drive_btns, text="Tai va chay ngay", style="Primary.TButton", command=lambda: threading.Thread(target=lambda: download_drive_links(True), daemon=True).start())
drive_download_run_btn.grid(row=0, column=1, sticky="ew", padx=(2,0))
drive_review_btn = ttk.Button(drive_box, text="Ra ten video Drive", state="disabled",
                               command=lambda: open_drive_asset_editor(False))
drive_review_btn.grid(row=4, column=3, sticky="e", pady=(5,0))
ttk.Label(drive_box, textvariable=drive_import_status_var, foreground="#0f9f6e").grid(
    row=4, column=0, columnspan=3, sticky="w", pady=(5,0))
out = ttk.Frame(drive_box); out.grid(row=5,column=0,columnspan=4,sticky="ew",pady=(8,0))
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

f2 = ttk.LabelFrame(left_col, text="2. Kích thước resize", padding=10)
f2.grid(row=2,column=0,sticky="ew",pady=6)
name_row = ttk.Frame(f2); name_row.pack(fill="x", pady=(0,8))
ttk.Label(name_row, text="Kiểu tên output:").pack(side="left")
ttk.Radiobutton(name_row, text="OS", variable=output_naming_mode_var, value="OS", command=mark_dirty).pack(side="left", padx=6)
ttk.Radiobutton(name_row, text="W2W", variable=output_naming_mode_var, value="W2W", command=mark_dirty).pack(side="left", padx=6)
ttk.Label(name_row, text="W2W tu dong lay ten luong tu ten video", foreground="#626b7a").pack(side="left", padx=(12,4))
row = ttk.Frame(f2); row.pack(fill="x")
ttk.Label(row, text="Gói:").pack(side="left")
ttk.Radiobutton(row, text="4 kích thước chính (9:16, 1:1, 16:9, 4:5)", variable=mode_var, value="4_sizes", command=mark_dirty).pack(side="left", padx=6)

f3 = ttk.LabelFrame(left_col, text="3. Xử lý nền", padding=10)
f3.grid(row=3,column=0,sticky="ew",pady=6)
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

f6g = ttk.LabelFrame(right_col, text="5. Upload NMS / Google GCS", padding=10)
f6g.grid(row=99, column=0, sticky="ew", pady=6)
use_gcs_chk = ttk.Checkbutton(f6g, text="Bật upload cloud sau khi resize", variable=use_gcs_var, command=lambda:(toggle_gcs(), mark_dirty()))
use_gcs_chk.grid(row=0,column=0,sticky="w")
gcs_body = ttk.Frame(f6g, padding=(0,6,0,0)); gcs_body.grid(row=1,column=0,sticky="ew")
gcs_body.columnconfigure(2, weight=1)

# Meta bucket entry var
meta_bucket_var = tk.StringVar(value=gcs_streams_map.get("Meta", ""))
google_bucket_var = tk.StringVar(value=gcs_streams_map.get("Google", ""))

def _on_meta_bucket_change(*_): gcs_streams_map["Meta"] = meta_bucket_var.get(); mark_dirty()
def _on_google_bucket_change(*_): gcs_streams_map["Google"] = google_bucket_var.get(); mark_dirty()

# Row 0: Meta stream
ttk.Checkbutton(gcs_body, text="Meta", variable=use_meta_var, command=mark_dirty).grid(row=0, column=0, sticky="w")
ttk.Label(gcs_body, text="Bucket:").grid(row=0, column=1, sticky="e", padx=(8,0))
meta_bkt_entry = ttk.Entry(gcs_body, textvariable=meta_bucket_var)
meta_bkt_entry.grid(row=0, column=2, sticky="ew", padx=4)
meta_bkt_entry.bind("<KeyRelease>", _on_meta_bucket_change)
ttk.Button(gcs_body, text="Kiểm tra", command=test_gcs).grid(row=0, column=3, padx=4)

# Row 1: Google stream
ttk.Checkbutton(gcs_body, text="Google", variable=use_google_var, command=lambda:(_toggle_google_ui(), mark_dirty())).grid(row=1, column=0, sticky="w")
ttk.Label(gcs_body, text="Bucket:").grid(row=1, column=1, sticky="e", padx=(8,0))
google_bkt_entry = ttk.Entry(gcs_body, textvariable=google_bucket_var)
google_bkt_entry.grid(row=1, column=2, sticky="ew", padx=4)
google_bkt_entry.bind("<KeyRelease>", _on_google_bucket_change)

# Row 2: Google parent channel (only visible when Google checked)
gcs_parent_label = ttk.Label(gcs_body, text="Kênh (Parent):")
gcs_parent_label.grid(row=2, column=0, sticky="e")
gcs_parent_combo = ttk.Combobox(gcs_body, textvariable=gcs_google_parent_var,
                                values=current_google_channels, width=22)
gcs_parent_combo.grid(row=2, column=1, columnspan=2, sticky="w", padx=4)
gcs_parent_combo.bind("<KeyRelease>", mark_dirty)
gcs_parent_combo.bind("<<ComboboxSelected>>", mark_dirty)
gcs_parent_manage_btn = ttk.Button(gcs_body, text="Quản lý...", command=lambda: open_channel_manager())
gcs_parent_manage_btn.grid(row=2, column=3, sticky="w", padx=0)

def _toggle_google_ui():
    if use_google_var.get():
        gcs_parent_label.grid(); gcs_parent_combo.grid(); gcs_parent_manage_btn.grid()
    else:
        gcs_parent_label.grid_remove(); gcs_parent_combo.grid_remove(); gcs_parent_manage_btn.grid_remove()
_toggle_google_ui()

# Row 3: Credentials
ttk.Label(gcs_body, text="Service account JSON:").grid(row=3, column=0, sticky="e", pady=4)
ttk.Entry(gcs_body, textvariable=gcs_creds_global_var).grid(row=3, column=1, columnspan=2, sticky="ew", padx=4)
ttk.Button(gcs_body, text="Chọn…",
           command=lambda: gcs_creds_global_var.set(filedialog.askopenfilename(filetypes=[["JSON","*.json"]]) or gcs_creds_global_var.get())
           ).grid(row=3, column=3, padx=4)

# Row 4: Upload buttons
gcs_direct_btn = ttk.Button(gcs_body, text="Upload Input không resize", command=lambda: threading.Thread(target=direct_upload_gcs_worker, daemon=True).start())
gcs_direct_btn.grid(row=4, column=1, columnspan=1, sticky="ew", pady=(4,0), padx=2)

gcs_retry_btn = ttk.Button(gcs_body, text="Upload lại Output", command=lambda: threading.Thread(target=retry_gcs_upload_worker, daemon=True).start())
gcs_retry_btn.grid(row=4, column=2, columnspan=2, sticky="ew", pady=(4,0), padx=2)

# Keep gcs_bucket_active_var for test_gcs compatibility
def _sync_active_bucket(*_):
    if use_meta_var.get(): gcs_bucket_active_var.set(meta_bucket_var.get())
    elif use_google_var.get(): gcs_bucket_active_var.set(google_bucket_var.get())
use_meta_var.trace_add("write", _sync_active_bucket)
use_google_var.trace_add("write", _sync_active_bucket)
_sync_active_bucket()

def toggle_gcs():
    if use_gcs_var.get(): 
        gcs_body.grid()
        _toggle_google_ui() # Trigger để hiện/ẩn parent combo đúng logic
    else: 
        gcs_body.grid_remove()
toggle_gcs()
f6g.grid_remove()

f6 = ttk.LabelFrame(left_col, text="4. App va dich drive local", padding=10)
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
ttk.Entry(search_row, textvariable=app_search_var).grid(row=0, column=1, sticky="ew", padx=4)
ttk.Button(search_row, text="Chọn hết", command=lambda: _select_all_visible()).grid(row=0, column=2, padx=2)
ttk.Button(search_row, text="Bỏ hết", command=lambda: _deselect_all()).grid(row=0, column=3, padx=2)
ttk.Button(search_row, text="Quản lý...", command=lambda: open_custom_links_manager()).grid(row=0, column=4, padx=(2,0))

# App checkbox list
app_list_frame = ttk.Frame(f6)
app_list_frame.grid(row=2, column=0, sticky="nsew")
f6.rowconfigure(2, weight=1)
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
        cb.pack(anchor="w", padx=2, pady=0, ipady=0)
    # Force update scrollregion
    app_inner_frame.update_idletasks()
    app_canvas.configure(scrollregion=app_canvas.bbox("all"))

def _on_app_toggle(key, var):
    if var.get(): _selected_app_set.add(key)
    else: _selected_app_set.discard(key)
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()

def _select_all_visible():
    for key, var in _app_check_vars.items():
        _selected_app_set.add(key)
        var.set(True)
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()

def _deselect_all():
    _selected_app_set.clear()
    for var in _app_check_vars.values(): var.set(False)
    _refresh_tag_chips()
    _refresh_app_list()
    update_summary()
    mark_dirty()

app_search_var.trace_add("write", _refresh_app_list)
_refresh_app_list()
_refresh_tag_chips()

# Also keep move_custom_link_combobox for compatibility with app manager
move_custom_link_combobox = ttk.Combobox(state="readonly", values=sorted(list(custom_links.keys())))
# Hidden — not packed, just for the manager to update

# RIGHT COLUMN
f7 = ttk.LabelFrame(right_col, text="Kết quả output và links upload", padding=12)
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
upload_count_label = tk.Label(progress_row, text="", anchor="w", fg="#e60000", bg="#fff3cd", font=("Segoe UI", 12, "bold"))
upload_count_label.pack(side="left", padx=(6,0))
progress_bar = ttk.Progressbar(bottom, mode="indeterminate", style="Status.Horizontal.TProgressbar")
progress_bar.pack(fill="x", pady=(8, 10))
ctrl = ttk.Frame(bottom); ctrl.pack(fill="x")
for col, weight in enumerate((1, 0, 1, 2, 1)):
    ctrl.columnconfigure(col, weight=weight)
copy_all_unc_btn = ttk.Button(ctrl, text="Copy Drive"); copy_all_unc_btn.grid(row=0, column=0, sticky="ew", padx=2)
copy_all_gcs_btn = ttk.Button(ctrl, text="Copy GCS"); copy_all_gcs_btn.grid(row=0, column=1, sticky="ew", padx=2)
copy_all_gcs_btn.grid_remove()
copy_all_unc_btn.config(command=lambda: copy_to_clipboard("\n".join(internal_unc_links)) if internal_unc_links else messagebox.showinfo("Drive local", "Chưa có đường dẫn drive local để copy."))
copy_all_gcs_btn.config(command=lambda: copy_to_clipboard("\n".join(cloud_console_links)) if cloud_console_links else messagebox.showinfo("GCS", "Chua co link GCS de copy."))
save_btn = ttk.Button(ctrl, text="Lưu cài đặt", command=lambda: save_all_settings())
save_btn.grid(row=0, column=2, sticky="ew", padx=2)
process_btn = ttk.Button(ctrl, text="RESIZE", style="Primary.TButton",
                         command=lambda: threading.Thread(target=_main_workflow_worker, daemon=True).start())
process_btn.grid(row=0, column=3, sticky="ew", padx=2)
cancel_btn = ttk.Button(ctrl, text="Hủy", style="Danger.TButton", state="disabled",
                        command=lambda: globals().__setitem__('cancel_flag', True))
cancel_btn.grid(row=0, column=4, sticky="ew", padx=2)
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
    global input_dirs, drive_import_dirs, drive_video_metadata, drive_rendered_output_dirs
    if messagebox.askyesno("Xác nhận", "Xoá toàn bộ thư mục Input?"):
        input_dirs = []; drive_import_dirs = []; drive_video_metadata = {}; drive_rendered_output_dirs = []
        refresh_input_listbox(); mark_dirty(); update_summary()
        drive_review_btn.config(state=tk.DISABLED)

def refresh_input_listbox():
    input_listbox.delete(0, tk.END)
    for p in input_dirs: input_listbox.insert(tk.END, p)

# ---------- APP MANAGER ----------
def open_custom_links_manager():
    win = tk.Toplevel(root); win.title("Quản lý App (Drive local)"); win.geometry("700x320"); win.transient(root); win.grab_set()
    left = ttk.Frame(win, padding=8); left.grid(row=0, column=0, sticky="ns")
    right = ttk.Frame(win, padding=8); right.grid(row=0, column=1, sticky="nsew"); right.columnconfigure(1, weight=1)

    ttk.Label(left, text="App:").pack(anchor="w")
    lst = tk.Listbox(left, width=26, height=12, exportselection=False); lst.pack()

    ttk.Label(right, text="Tên App:").grid(row=0, column=0, sticky="e")
    name = tk.StringVar(); ttk.Entry(right, textvariable=name).grid(row=0, column=1, sticky="ew", padx=4, columnspan=2)

    ttk.Label(right, text="Đường dẫn drive local:").grid(row=1, column=0, sticky="e")
    folder = tk.StringVar(); ttk.Entry(right, textvariable=folder).grid(row=1, column=1, sticky="ew", padx=4)
    ttk.Button(right, text="Chọn…", command=lambda: folder.set(filedialog.askdirectory() or folder.get())).grid(row=1, column=2)

    pin_var = tk.BooleanVar()
    ttk.Checkbutton(right, text="⭐ Ghim App", variable=pin_var).grid(row=2, column=1, sticky="w", pady=6)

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
            name.set(""); folder.set(""); pin_var.set(False); return
        k = lst.get(lst.curselection()); d = custom_links.get(k,{})
        name.set(k); folder.set(d.get("folder","")); pin_var.set(d.get("pinned", False))

    def save():
        new_key = name.get().strip()
        if not new_key: return
        original_key = lst.get(lst.curselection()) if lst.curselection() else None
        if original_key and original_key != new_key and original_key in custom_links:
            del custom_links[original_key]
        custom_links[new_key] = {"folder": folder.get().strip(), "pinned": pin_var.get()}
        save_custom_links()
        move_custom_link_var.set(new_key)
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
            custom_links.pop(k, None); save_custom_links(); refresh(); name.set(""); folder.set(""); pin_var.set(False); mark_dirty()

    def duplicate():
        if not lst.curselection(): messagebox.showwarning("Chưa chọn", "Chọn App để nhân bản.", parent=win); return
        original_key = lst.get(lst.curselection()); new_key = f"{original_key} Copy"; c=2
        while new_key in custom_links: new_key = f"{original_key} Copy {c}"; c+=1
        custom_links[new_key] = custom_links[original_key].copy()
        save_custom_links(); refresh(); mark_dirty()

    btn_frame = ttk.Frame(right); btn_frame.grid(row=3, column=0, columnspan=3, pady=8, sticky="ew")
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
          user_email_var, gcs_creds_global_var, gcs_google_parent_var, drive_download_root_var,
          drive_oauth_client_var, output_naming_mode_var, w2w_flow_name_var]:
    v.trace_add("write", mark_dirty)
drive_oauth_client_var.trace_add("write", lambda *_: refresh_drive_auth_status_text())

def _toggle_output_naming_ui(*_):
    return

_toggle_output_naming_ui()

# Riêng Bucket Active cũng cần mark dirty nhưng đã xử lý ở on_bucket_change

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
    config["use_gcs"]=False
    config["use_meta"]=use_meta_var.get()
    config["use_google"]=use_google_var.get()
    config["gcs_credentials_global"]=gcs_creds_global_var.get().strip()
    config["gcs_google_parent_folder"]=gcs_google_parent_var.get().strip()
    config["drive_download_root"]=drive_download_root_var.get().strip()
    config["drive_auto_rename"]=drive_auto_rename_var.get()
    config["drive_oauth_client_file"]=drive_oauth_client_var.get().strip()
    config["output_naming_mode"]=output_naming_mode_var.get().strip().upper() or "OS"
    config["w2w_flow_name"]=w2w_flow_name_var.get().strip()
    for retired_key in ("asana_pat", "last_asana_task_id", "asana_project_url",
                        "last_asana_task_name", "asana_field_gid", "asana_option_gid",
                        "use_asana", "asana_pat_main"):
        config.pop(retired_key, None)
    
    # Save gcs_streams map is handled inside save_config_data
    save_config_data(config)
    
    _dirty = False
    messagebox.showinfo("Lưu", "Đã lưu cài đặt.")

def on_close():
    if _dirty:
        ans = messagebox.askyesnocancel("Thoát", "Bạn có thay đổi chưa lưu. Lưu trước khi thoát?")
        if ans is None: return
        if ans: save_all_settings()
    root.destroy()
root.protocol("WM_DELETE_WINDOW", on_close)

refresh_input_listbox()
update_summary()
root.mainloop()
