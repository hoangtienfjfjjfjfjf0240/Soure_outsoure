import os


DEFAULT_APP_DISCOVERY_ROOT = (
    r"G:\Shared drives\iKame Apps - Creative\Creative Asset - MKT"
)
CREATIVE_ADS_FOLDER_NAME = "Creative Ads"


def standard_app_config(app_directory):
    """Return conventional Drive-local destinations for one app directory."""
    creative_ads = os.path.join(app_directory, CREATIVE_ADS_FOLDER_NAME)
    video_folder = os.path.join(creative_ads, "Video")
    return {
        "folder": video_folder,
        "video_folder": video_folder,
        "image_folder": os.path.join(creative_ads, "Image", "Input"),
        "pinned": False,
        "sync_managed": True,
    }


def discover_apps(discovery_root):
    """Discover direct child apps that already contain a Creative Ads folder."""
    root = os.path.abspath(str(discovery_root or "").strip())
    if not root or not os.path.isdir(root):
        raise FileNotFoundError(
            f"Không truy cập được thư mục gốc ứng dụng: {discovery_root}"
        )

    discovered = {}
    with os.scandir(root) as entries:
        for entry in sorted(entries, key=lambda item: item.name.lower()):
            try:
                is_directory = entry.is_dir()
            except OSError:
                continue
            if not is_directory:
                continue
            creative_ads = os.path.join(entry.path, CREATIVE_ADS_FOLDER_NAME)
            if not os.path.isdir(creative_ads):
                continue
            discovered[entry.name] = standard_app_config(entry.path)
    return discovered


def merge_discovered_apps(existing_apps, discovered_apps):
    """Add discovered apps while preserving paths edited manually by users."""
    merged = {
        name: dict(app_config) if isinstance(app_config, dict) else {}
        for name, app_config in (existing_apps or {}).items()
    }
    added = []
    updated = []

    for name, discovered_config in discovered_apps.items():
        if name not in merged:
            merged[name] = dict(discovered_config)
            added.append(name)
            continue

        current = merged[name]
        changed = False
        managed = bool(current.get("sync_managed"))
        for key in ("folder", "video_folder", "image_folder"):
            if managed or not str(current.get(key) or "").strip():
                value = discovered_config[key]
                if not managed and key == "folder":
                    value = str(current.get("video_folder") or value).strip()
                elif not managed and key == "video_folder":
                    value = str(current.get("folder") or value).strip()
                if current.get(key) != value:
                    current[key] = value
                    changed = True
        if "pinned" not in current:
            current["pinned"] = False
            changed = True
        if managed and current.get("sync_managed") is not True:
            current["sync_managed"] = True
            changed = True
        if changed:
            updated.append(name)

    return merged, added, updated


def missing_standard_directories(discovered_apps):
    missing = []
    for app_name, app_config in discovered_apps.items():
        for key in ("video_folder", "image_folder"):
            path = app_config[key]
            if not os.path.isdir(path):
                missing.append((app_name, key, path))
    return missing


def create_missing_standard_directories(discovery_root, discovered_apps):
    """Create only conventional Video and Image/Input directories below root."""
    root = os.path.abspath(discovery_root)
    created = []
    for app_name, key, path in missing_standard_directories(discovered_apps):
        destination = os.path.abspath(path)
        try:
            inside_root = os.path.commonpath([root, destination]) == root
        except ValueError:
            inside_root = False
        if not inside_root:
            raise ValueError(f"Đường dẫn nằm ngoài thư mục gốc ứng dụng: {path}")
        os.makedirs(destination, exist_ok=True)
        created.append((app_name, key, destination))
    return created
