import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime

from autoresize_tool.app_discovery import (
    create_missing_standard_directories,
    discover_apps,
    merge_discovered_apps,
    missing_standard_directories,
)
from autoresize_tool.media import (
    copy_files_flat,
    copy_image_assets,
    dated_upload_root,
    extract_video_thumbnail,
    image_asset_item,
    inspect_local_image_assets,
    image_folder_from_config,
    is_dated_folder_name,
    is_image_asset,
    thumbnail_folder_from_config,
    validate_image_items_for_upload,
    validate_image_source_folders,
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
        self.assertFalse(is_image_asset("animation.gif", "image/gif"))
        self.assertFalse(is_image_asset("source.bmp", "image/bmp"))

    def test_local_image_inspection_reports_unsupported_files(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "ImagePack")
            nested = os.path.join(source, "Nested")
            os.makedirs(nested)
            for relative_path in (
                "creative.PNG",
                os.path.join("Nested", "notes.txt"),
                "animation.gif",
                "Thumbs.db",
            ):
                path = os.path.join(source, relative_path)
                with open(path, "wb") as handle:
                    handle.write(b"test")

            image_items, skipped_files = inspect_local_image_assets([source])

            self.assertEqual(len(image_items), 1)
            self.assertEqual(
                image_items[0]["destination_relative"],
                os.path.join("ImagePack", "creative.PNG"),
            )
            self.assertEqual(
                sorted(os.path.basename(path) for path in skipped_files),
                ["animation.gif", "notes.txt"],
            )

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

    def test_image_folder_is_derived_from_video_folder(self):
        video_folder = os.path.join("G:\\", "Apps", "Demo", "Creative Ads", "Video")

        self.assertEqual(
            image_folder_from_config({"video_folder": video_folder}),
            os.path.join("G:\\", "Apps", "Demo", "Creative Ads", "Image", "Input"),
        )

    def test_direct_drive_image_reports_dated_root_not_file_as_folder(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "source.png")
            destination_root = os.path.join(root, "destination")
            with open(source, "wb") as handle:
                handle.write(b"image")

            copied_dirs, copied_files = copy_image_assets(
                [image_asset_item(source, "source.png")],
                destination_root,
            )

            self.assertEqual(copied_dirs, [destination_root])
            self.assertEqual(copied_files, [os.path.join(destination_root, "source.png")])

    def test_valid_date_folder_names_are_detected(self):
        self.assertTrue(is_dated_folder_name("2609"))
        self.assertTrue(is_dated_folder_name("260907"))
        self.assertFalse(is_dated_folder_name("2613"))
        self.assertFalse(is_dated_folder_name("260931"))
        self.assertFalse(is_dated_folder_name("Theme2609"))

    def test_image_upload_rejects_nested_month_or_day_folders(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "banner.png")
            with open(source, "wb") as handle:
                handle.write(b"image")
            items = [image_asset_item(
                source,
                "banner.png",
                os.path.join("2609", "260907", "Theme_A"),
            )]

            with self.assertRaisesRegex(ValueError, "folder Theme"):
                validate_image_items_for_upload(items)

    def test_image_upload_accepts_theme_folder_and_subfolders(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "banner.png")
            with open(source, "wb") as handle:
                handle.write(b"image")
            items = [image_asset_item(
                source,
                "banner.png",
                os.path.join("Theme_A", "Static", "VN"),
            )]

            self.assertTrue(validate_image_items_for_upload(items))

    def test_multi_theme_folder_selection_is_valid(self):
        with tempfile.TemporaryDirectory() as root:
            first = os.path.join(root, "Theme_A")
            second = os.path.join(root, "Theme_B")
            os.makedirs(first)
            os.makedirs(second)

            self.assertTrue(validate_image_source_folders([first, second]))

    def test_multi_theme_selection_rejects_duplicate_names(self):
        with tempfile.TemporaryDirectory() as root:
            first = os.path.join(root, "Batch_A", "Theme")
            second = os.path.join(root, "Batch_B", "Theme")
            os.makedirs(first)
            os.makedirs(second)

            with self.assertRaisesRegex(ValueError, "trùng tên"):
                validate_image_source_folders([first, second])

    def test_multi_theme_selection_rejects_parent_and_child(self):
        with tempfile.TemporaryDirectory() as root:
            parent = os.path.join(root, "Theme_A")
            child = os.path.join(parent, "Static")
            os.makedirs(child)

            with self.assertRaisesRegex(ValueError, "folder cha"):
                validate_image_source_folders([parent, child])

    def test_multi_theme_selection_rejects_date_folder(self):
        with tempfile.TemporaryDirectory() as root:
            dated = os.path.join(root, "260907")
            os.makedirs(dated)

            with self.assertRaisesRegex(ValueError, "folder ngày tháng"):
                validate_image_source_folders([dated])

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

class AppDiscoveryTests(unittest.TestCase):
    def test_discovery_adds_only_direct_apps_with_creative_ads(self):
        with tempfile.TemporaryDirectory() as root:
            app_root = os.path.join(root, "New_App")
            os.makedirs(os.path.join(app_root, "Creative Ads"))
            os.makedirs(os.path.join(root, "Tool"))
            os.makedirs(os.path.join(app_root, "Nested_App", "Creative Ads"))

            discovered = discover_apps(root)

            self.assertEqual(list(discovered), ["New_App"])
            self.assertEqual(
                discovered["New_App"]["video_folder"],
                os.path.join(app_root, "Creative Ads", "Video"),
            )

    def test_sync_preserves_manual_paths_and_adds_new_apps(self):
        discovered = {
            "Manual_App": {
                "folder": "G:/Root/Manual_App/Creative Ads/Video",
                "video_folder": "G:/Root/Manual_App/Creative Ads/Video",
                "image_folder": "G:/Root/Manual_App/Creative Ads/Image/Input",
                "pinned": False,
                "sync_managed": True,
            },
            "New_App": {
                "folder": "G:/Root/New_App/Creative Ads/Video",
                "video_folder": "G:/Root/New_App/Creative Ads/Video",
                "image_folder": "G:/Root/New_App/Creative Ads/Image/Input",
                "pinned": False,
                "sync_managed": True,
            },
        }
        existing = {
            "Manual_App": {
                "video_folder": "D:/Custom/Video",
                "image_folder": "D:/Custom/Image",
                "pinned": True,
                "sync_managed": False,
            }
        }

        merged, added, updated = merge_discovered_apps(existing, discovered)

        self.assertEqual(added, ["New_App"])
        self.assertEqual(updated, ["Manual_App"])
        self.assertEqual(merged["Manual_App"]["folder"], "D:/Custom/Video")
        self.assertEqual(merged["Manual_App"]["video_folder"], "D:/Custom/Video")
        self.assertEqual(merged["Manual_App"]["image_folder"], "D:/Custom/Image")
        self.assertTrue(merged["Manual_App"]["pinned"])

    def test_missing_standard_directories_are_created_inside_root(self):
        with tempfile.TemporaryDirectory() as root:
            app_root = os.path.join(root, "New_App")
            os.makedirs(os.path.join(app_root, "Creative Ads"))
            discovered = discover_apps(root)

            self.assertEqual(len(missing_standard_directories(discovered)), 2)
            created = create_missing_standard_directories(root, discovered)

            self.assertEqual(len(created), 2)
            self.assertEqual(missing_standard_directories(discovered), [])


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
