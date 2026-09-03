import base64
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from .storage import load_json, save_json_atomic


DRIVE_SCOPES = ("https://www.googleapis.com/auth/drive.readonly",)
DEFAULT_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"


def token_file(cache_dir):
    return os.path.join(cache_dir, "drive_oauth_token.json")


def clear_token(cache_dir):
    path = token_file(cache_dir)
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def is_revoked_error(message):
    text = (message or "").strip().lower()
    return any(
        phrase in text
        for phrase in (
            "token has been expired or revoked",
            "invalid_grant",
            "expired or revoked",
            "revoked",
        )
    )


def read_client(path):
    if not path or not os.path.isfile(path):
        raise RuntimeError("Không tìm thấy file oauth_client.json cho Google Drive.")
    raw = load_json(path, {})
    cfg = raw.get("installed") or raw.get("web") or raw
    client_id = str(cfg.get("client_id", "")).strip()
    if not client_id:
        raise RuntimeError("oauth_client.json không có client_id hợp lệ.")
    return {
        "client_id": client_id,
        "client_secret": str(cfg.get("client_secret", "")).strip(),
        "auth_uri": cfg.get("auth_uri") or DEFAULT_AUTH_URI,
        "token_uri": cfg.get("token_uri") or DEFAULT_TOKEN_URI,
    }


def save_token(cache_dir, token_data):
    payload = dict(token_data or {})
    if payload.get("expires_in"):
        payload["expires_at"] = int(time.time()) + int(payload["expires_in"]) - 60
    save_json_atomic(token_file(cache_dir), payload)


def load_token(cache_dir):
    path = token_file(cache_dir)
    if not os.path.isfile(path):
        return None
    return load_json(path, None)


def access_token_valid(token_data):
    if not token_data or not token_data.get("access_token"):
        return False
    return int(token_data.get("expires_at") or 0) > int(time.time()) + 30


def refresh_token(client_cfg, token_data, cache_dir, ssl_verify=True):
    refresh_value = str((token_data or {}).get("refresh_token", "")).strip()
    if not refresh_value:
        raise RuntimeError("Phiên Google Drive không có refresh token. Hãy đăng nhập lại.")
    response = requests.post(
        client_cfg["token_uri"],
        data={
            "client_id": client_cfg["client_id"],
            "client_secret": client_cfg["client_secret"],
            "refresh_token": refresh_value,
            "grant_type": "refresh_token",
        },
        timeout=60,
        verify=ssl_verify,
    )
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400:
        message = data.get("error_description") or data.get("error") or response.text
        if is_revoked_error(message):
            clear_token(cache_dir)
            raise RuntimeError(
                "Phiên đăng nhập Google Drive đã hết hạn hoặc bị thu hồi. "
                "Hãy bấm 'Đăng nhập Google' lại."
            )
        raise RuntimeError(message or "Không làm mới được token Google Drive.")
    merged = dict(token_data or {})
    merged.update(data)
    merged["refresh_token"] = refresh_value
    save_token(cache_dir, merged)
    return load_token(cache_dir)


def fetch_account_email(session):
    try:
        response = session.get(
            "https://www.googleapis.com/drive/v3/about",
            params={"fields": "user(emailAddress,displayName)"},
            timeout=60,
        )
        response.raise_for_status()
        user = (response.json().get("user") or {})
        return user.get("emailAddress") or user.get("displayName") or ""
    except Exception:
        return ""


def interactive_login(client_path, cache_dir, ssl_verify=True, clipboard=None, ui_pump=None):
    client_cfg = read_client(client_path)
    verifier = secrets.token_urlsafe(64).rstrip("=")
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")

    class OAuthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlparse(self.path).query)
            self.server.auth_code = query.get("code", [None])[0]
            self.server.auth_error = query.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if self.server.auth_code:
                body = "<h3>Đăng nhập Google thành công.</h3>Bạn có thể đóng cửa sổ này."
            else:
                body = "<h3>Đăng nhập Google thất bại.</h3>Bạn có thể đóng cửa sổ này."
            self.wfile.write(f"<html><body>{body}</body></html>".encode("utf-8"))

        def log_message(self, _format, *_args):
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
        except OSError:
            pass
    if not opened:
        opened = bool(webbrowser.open(auth_url, new=1))
    if not opened:
        if clipboard:
            try:
                clipboard.copy(auth_url)
            except Exception:
                pass
        server.server_close()
        raise RuntimeError(
            "Không mở được trình duyệt đăng nhập Google. "
            "Hãy đặt trình duyệt mặc định rồi thử lại."
        )

    deadline = time.time() + 240
    while time.time() < deadline and not server.auth_code and not server.auth_error:
        server.handle_request()
        if ui_pump:
            ui_pump()
    server.server_close()
    if server.auth_error:
        raise RuntimeError(f"Google OAuth lỗi: {server.auth_error}")
    if not server.auth_code:
        raise RuntimeError("Hết thời gian chờ đăng nhập Google. Hãy thử lại.")

    response = requests.post(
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
        verify=ssl_verify,
    )
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400:
        raise RuntimeError(data.get("error_description") or data.get("error") or response.text)
    save_token(cache_dir, data)
    return load_token(cache_dir)


def make_session(
    client_path,
    cache_dir,
    interactive=False,
    ssl_verify=True,
    clipboard=None,
    ui_pump=None,
):
    client_cfg = read_client(client_path)
    token_data = load_token(cache_dir)
    if not token_data and not interactive:
        raise RuntimeError("Chưa đăng nhập Google Drive trên máy này.")
    if not token_data:
        token_data = interactive_login(client_path, cache_dir, ssl_verify, clipboard, ui_pump)
    if not access_token_valid(token_data):
        try:
            token_data = refresh_token(client_cfg, token_data, cache_dir, ssl_verify)
        except Exception as exc:
            message = str(exc).strip() or "Google Drive token không hợp lệ."
            if interactive and is_revoked_error(message):
                clear_token(cache_dir)
                token_data = interactive_login(client_path, cache_dir, ssl_verify, clipboard, ui_pump)
            else:
                raise RuntimeError(message) from exc
    if not token_data or not token_data.get("access_token"):
        raise RuntimeError("Không lấy được access token Google Drive.")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token_data['access_token']}"})
    session.verify = ssl_verify
    return session, fetch_account_email(session)
