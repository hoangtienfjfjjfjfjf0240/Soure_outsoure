import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime

from autoresize_tool.media import (
    copy_files_flat,
    copy_image_assets,
    dated_upload_root,
    extract_video_thumbnail,
    image_asset_item,
    is_image_asset,
    thumbnail_folder_from_config,
)
from autoresize_tool.naming import asset_folder_name, initial_asset_metadata
from autoresize_tool.platform_paths import (
    application_data_dir,
    configured_path_for_platform,
    default_resize_output_root,
)
from autoresize_tool.storage import next_available_path
from autoresize_tool.targets import build_app_target_snapshot
from autoresize_tool.theme_rules import folders_ready_for_upload


class OutputPathTests(unittest.TestCase):
    def test_image_ads_use_month_and_day_folders(self):
        destination = os.path.join("G:\\", "App", "Creative Ads", "Image", "Input")

        result = dated_upload_root(destination, datetime(2026, 8, 25))

        self.assertEqual(result, os.path.join(destination, "2608", "260825"))

    def test_existing_output_gets_a_numbered_path(self):
        with tempfile.TemporaryDirectory() as root:
            original = os.path.join(root, "video.mp4")
            with open(original, "wb") as handle:
                handle.write(b"original")

            self.assertEqual(next_available_path(original), os.path.join(root, "video_2.mp4"))

    def test_image_copy_does_not_overwrite_existing_asset(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "source.png")
            destination_root = os.path.join(root, "destination")
            os.makedirs(os.path.join(destination_root, "batch"))
            existing = os.path.join(destination_root, "batch", "source.png")
            with open(source, "wb") as handle:
                handle.write(b"new")
            with open(existing, "wb") as handle:
                handle.write(b"old")

            _, copied = copy_image_assets(
                [{
                    "source_path": source,
                    "source_name": "source.png",
                    "destination_relative": os.path.join("batch", "source.png"),
                }],
                destination_root,
            )

            with open(existing, "rb") as handle:
                self.assertEqual(handle.read(), b"old")
            self.assertEqual(copied, [os.path.join(destination_root, "batch", "source_2.png")])

    def test_drive_image_item_preserves_folder_hierarchy(self):
        item = image_asset_item(
            os.path.join("C:\\", "downloads", "banner.png"),
            "banner.png",
            os.path.join("Campaign", "Static"),
        )

        self.assertEqual(
            item["destination_relative"],
            os.path.join("Campaign", "Static", "banner.png"),
        )

    def test_drive_image_detection_accepts_extension_or_mime(self):
        self.assertTrue(is_image_asset("creative.webp"))
        self.assertTrue(is_image_asset("asset-without-extension", "image/png"))
        self.assertFalse(is_image_asset("creative.mp4", "video/mp4"))

    def test_thumbnail_folder_is_derived_from_video_folder(self):
        video_folder = os.path.join("G:\\", "Apps", "Demo", "Creative Ads", "Video")

        thumbnail_folder = thumbnail_folder_from_config({"video_folder": video_folder})

        self.assertEqual(
            thumbnail_folder,
            os.path.join("G:\\", "Apps", "Demo", "Creative Ads", "Thumbnail"),
        )

    def test_explicit_thumbnail_folder_is_preserved(self):
        configured = os.path.join("G:\\", "Custom", "Thumbnails")

        self.assertEqual(
            thumbnail_folder_from_config({
                "video_folder": os.path.join("G:\\", "Apps", "Video"),
                "thumbnail_folder": configured,
            }),
            configured,
        )

    def test_flat_thumbnail_copy_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "source", "asset.jpg")
            destination = os.path.join(root, "destination")
            os.makedirs(os.path.dirname(source))
            os.makedirs(destination)
            with open(source, "wb") as handle:
                handle.write(b"new thumbnail")
            existing = os.path.join(destination, "asset.jpg")
            with open(existing, "wb") as handle:
                handle.write(b"existing thumbnail")

            copied = copy_files_flat([source], destination)

            with open(existing, "rb") as handle:
                self.assertEqual(handle.read(), b"existing thumbnail")
            self.assertEqual(copied, [os.path.join(destination, "asset_2.jpg")])

    def test_thumbnail_is_extracted_from_rendered_video(self):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if os.name == "nt":
            ffmpeg = os.path.join(project_root, "bin", "ffmpeg.exe")
            ffprobe = os.path.join(project_root, "bin", "ffprobe.exe")
        else:
            ffmpeg = shutil.which("ffmpeg")
            ffprobe = shutil.which("ffprobe")
        self.assertTrue(ffmpeg and ffprobe)
        with tempfile.TemporaryDirectory() as root:
            video = os.path.join(root, "sample_169.mp4")
            thumbnail = os.path.join(root, "sample_169.jpg")
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=blue:s=320x180:d=0.2",
                    "-pix_fmt",
                    "yuv420p",
                    video,
                ],
                check=True,
            )

            extract_video_thumbnail(video, thumbnail, ffmpeg)

            dimensions = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height",
                    "-of",
                    "csv=s=x:p=0",
                    thumbnail,
                ],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            self.assertEqual(dimensions, "320x180")


class ThemeUploadRuleTests(unittest.TestCase):
    def test_ordinary_local_folder_is_not_treated_as_zero_video_theme(self):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "LocalBatch")
            os.makedirs(folder)

            ready, skipped = folders_ready_for_upload(root, [folder], [], minimum_videos=5)

            self.assertEqual(ready, [folder])
            self.assertEqual(skipped, [])

    def test_structured_theme_requires_five_unique_sources(self):
        with tempfile.TemporaryDirectory() as root:
            metadata_values = []
            for index in range(4):
                metadata = initial_asset_metadata("Theme_App_Label_EN.mp4")
                metadata["source_path"] = os.path.join(root, f"source_{index}.mp4")
                metadata_values.append(metadata)
            folder = os.path.join(root, asset_folder_name(metadata_values[0]))
            os.makedirs(folder)

            ready, skipped = folders_ready_for_upload(
                root, [folder], metadata_values, minimum_videos=5
            )

            self.assertEqual(ready, [])
            self.assertEqual(skipped, [(folder, 4)])

            fifth = initial_asset_metadata("Theme_App_Label_EN.mp4")
            fifth["source_path"] = os.path.join(root, "source_4.mp4")
            ready, skipped = folders_ready_for_upload(
                root, [folder], [*metadata_values, fifth], minimum_videos=5
            )
            self.assertEqual(ready, [folder])
            self.assertEqual(skipped, [])


class AppTargetTests(unittest.TestCase):
    def test_target_snapshot_stays_on_original_selected_app(self):
        links = {
            "App_A": {"video_folder": "G:/App_A/Video"},
            "App_B": {"video_folder": "G:/App_B/Video"},
        }

        selected, targets = build_app_target_snapshot(links, ["App_A"])
        links["App_A"]["video_folder"] = "G:/Changed/Video"

        self.assertEqual(selected, ("App_A",))
        self.assertEqual(targets["App_A"]["video_folder"], "G:/App_A/Video")
        self.assertNotIn("App_B", targets)

    def test_unknown_selected_app_is_rejected(self):
        with self.assertRaises(ValueError):
            build_app_target_snapshot({"App_A": {}}, ["Deleted_App"])


class MacPathTests(unittest.TestCase):
    def test_mac_application_data_uses_library(self):
        self.assertEqual(
            application_data_dir(platform="darwin", home="/Users/tester"),
            "/Users/tester/Library/Application Support/AutoResizeTool",
        )

    def test_mac_output_uses_movies_folder(self):
        self.assertEqual(
            default_resize_output_root(platform="darwin", home="/Users/tester"),
            "/Users/tester/Movies/AutoResizeTool/Output",
        )

    def test_windows_shared_drive_path_is_translated_on_mac(self):
        translated = configured_path_for_platform(
            r"G:\Shared drives\iKame Apps - Creative\App\Creative Ads\Video",
            platform="darwin",
            shared_drives_root="/Users/tester/Library/CloudStorage/GoogleDrive-user/Shared drives",
        )
        self.assertEqual(
            translated,
            "/Users/tester/Library/CloudStorage/GoogleDrive-user/Shared drives/"
            "iKame Apps - Creative/App/Creative Ads/Video",
        )


if __name__ == "__main__":
    unittest.main()
