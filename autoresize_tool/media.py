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


def copy_image_assets(image_items, destination_root):
    if image_items and not destination_root:
        raise RuntimeError("App chưa có đường dẫn Drive local Image.")
    copied_directories = []
    copied_files = []
    for item in image_items:
        source_path = item.get("source_path", "")
        if not os.path.isfile(source_path):
            continue
        destination_dir = destination_root
        os.makedirs(destination_dir, exist_ok=True)
        destination_path = os.path.join(
            destination_dir,
            sanitize_filename(item.get("source_name") or os.path.basename(source_path)),
        )
        shutil.copy2(source_path, destination_path)
        if destination_dir not in copied_directories:
            copied_directories.append(destination_dir)
        copied_files.append(destination_path)
    return copied_directories, copied_files
