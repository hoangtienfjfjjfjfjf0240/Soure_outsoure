import os
import shutil

from .naming import sanitize_filename


IMAGE_EXTS = (
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
)


def is_image_asset(name, mime_type=""):
    lower_name = (name or "").lower()
    lower_mime = (mime_type or "").lower()
    return lower_name.endswith(IMAGE_EXTS) or lower_mime.startswith("image/")


def collect_local_image_assets(folder_paths):
    image_items = []
    for folder_path in folder_paths:
        source_root = os.path.abspath(folder_path)
        if not os.path.isdir(source_root):
            continue
        root_name = sanitize_filename(os.path.basename(os.path.normpath(source_root)))
        for current_root, directory_names, file_names in os.walk(source_root):
            directory_names.sort(key=str.lower)
            for file_name in sorted(file_names, key=str.lower):
                if not is_image_asset(file_name):
                    continue
                source_path = os.path.join(current_root, file_name)
                relative_path = os.path.relpath(source_path, source_root)
                destination_relative = os.path.join(root_name, relative_path)
                image_items.append({
                    "source_path": source_path,
                    "source_name": file_name,
                    "destination_relative": destination_relative,
                })
    return image_items


def _safe_destination_relative(item):
    relative_path = item.get("destination_relative", "")
    if not relative_path:
        relative_path = item.get("source_name", "")
    parts = []
    for part in relative_path.replace("\\", "/").split("/"):
        if part in ("", ".", ".."):
            continue
        parts.append(sanitize_filename(part))
    return os.path.join(*parts) if parts else sanitize_filename(
        os.path.basename(item.get("source_path", "image"))
    )


def copy_image_assets(image_items, destination_root):
    if image_items and not destination_root:
        raise RuntimeError("App chưa có đường dẫn Drive local Image.")
    copied_directories = []
    copied_files = []
    for item in image_items:
        source_path = item.get("source_path", "")
        if not os.path.isfile(source_path):
            continue
        destination_path = os.path.join(
            destination_root,
            _safe_destination_relative(item),
        )
        destination_dir = os.path.dirname(destination_path)
        os.makedirs(destination_dir, exist_ok=True)
        if os.path.normcase(os.path.abspath(source_path)) != os.path.normcase(os.path.abspath(destination_path)):
            shutil.copy2(source_path, destination_path)
        copied_root = os.path.join(destination_root, _safe_destination_relative(item).split(os.sep)[0])
        if copied_root not in copied_directories:
            copied_directories.append(copied_root)
        copied_files.append(destination_path)
    return copied_directories, copied_files
