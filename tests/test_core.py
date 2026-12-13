"""
Automated unit and integration tests for Toplu Video Kesici.
"""
import os
import sys
import tempfile
import subprocess
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import time_utils
import i18n
import settings_manager
import updater
import video_preview
from video_engine import FFmpegCutter, UnifiedVideoCutter, find_ffmpeg_exe
from batch_processor import BatchProcessor, scan_videos, resolve_safe_output_path
from avidemux_engine import AvidemuxCutter, build_tinypy_script


class TestTimeUtils(unittest.TestCase):
    def test_parse_numeric_and_colons(self):
        self.assertAlmostEqual(time_utils.parse_time_to_seconds("4"), 4.0)
        self.assertAlmostEqual(time_utils.parse_time_to_seconds("4,5"), 4.5)
        self.assertAlmostEqual(time_utils.parse_time_to_seconds("01:30"), 90.0)
        self.assertAlmostEqual(time_utils.parse_time_to_seconds("01:02:03.500"), 3723.5)
        self.assertAlmostEqual(time_utils.parse_time_to_seconds(""), 0.0)

    def test_invalid_raises(self):
        with self.assertRaises(ValueError):
            time_utils.parse_time_to_seconds("abc:def")

    def test_format(self):
        self.assertEqual(time_utils.format_seconds_to_hhmmss(4.0), "00:00:04.000")
        self.assertEqual(time_utils.format_seconds_to_hhmmss(3661.25), "01:01:01.250")

    def test_compute_kept_segments(self):
        # 10-min video: A=2m (120s), B=9m (540s), excludes 4-6m and 7-7.5m
        kept = time_utils.compute_kept_segments(120.0, 540.0, [(240.0, 360.0), (420.0, 450.0)])
        self.assertEqual(kept, [(120.0, 240.0), (360.0, 420.0), (450.0, 540.0)])
        # Overlapping excludes
        kept_overlap = time_utils.compute_kept_segments(10.0, 100.0, [(20.0, 40.0), (30.0, 50.0)])
        self.assertEqual(kept_overlap, [(10.0, 20.0), (50.0, 100.0)])
        # Full exclusion
        self.assertEqual(time_utils.compute_kept_segments(10.0, 50.0, [(5.0, 60.0)]), [])


class TestI18n(unittest.TestCase):
    def test_tr_and_en_keys_match(self):
        tr_keys = set(i18n.TRANSLATIONS["TR"].keys())
        en_keys = set(i18n.TRANSLATIONS["EN"].keys())
        self.assertEqual(tr_keys, en_keys)

    def test_no_country_flags_or_wrong_codes(self):
        self.assertEqual(set(i18n.TRANSLATIONS.keys()), {"TR", "EN"})
        self.assertEqual(i18n.normalize_lang("en"), "EN")
        self.assertEqual(i18n.normalize_lang("unknown"), "TR")


class TestSettingsManager(unittest.TestCase):
    def test_roundtrip_temp_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            loaded = settings_manager.load_settings(cfg_path)
            self.assertEqual(loaded["language"], "TR")
            self.assertEqual(loaded["engine"], "auto")
            self.assertEqual(loaded["avidemux_path"], "")

            loaded["language"] = "EN"
            loaded["first_n_seconds"] = 7.5
            settings_manager.save_settings(loaded, cfg_path)

            reloaded = settings_manager.load_settings(cfg_path)
            self.assertEqual(reloaded["language"], "EN")
            self.assertEqual(reloaded["first_n_seconds"], 7.5)


class TestUpdater(unittest.TestCase):
    def test_semver_comparison(self):
        self.assertTrue(updater.is_newer_version("1.0.1", "1.0.0"))
        self.assertTrue(updater.is_newer_version("v2.0.0", "1.9.9"))
        self.assertFalse(updater.is_newer_version("1.0.0", "1.0.0"))
        self.assertFalse(updater.is_newer_version("0.9.9", "1.0.0"))

    def test_unreachable_url_graceful(self):
        res = updater.check_for_updates(api_url="http://127.0.0.1:9/nonexistent", timeout=1)
        self.assertEqual(res["status"], "error")
        self.assertIsNotNone(res["error"])

    def test_live_github_redirect_fallback(self):
        res = updater.check_for_updates(timeout=6)
        self.assertIn(res["status"], ("up_to_date", "update_available"), res)
        self.assertIsNone(res["error"])


class TestAvidemuxQuoting(unittest.TestCase):
    def test_tinypy_path_escaping(self):
        script = build_tinypy_script(
            input_path=r'C:\Videos\my "test" clip.mp4',
            output_path=r'C:\Videos\out\clip.mp4',
            start_us=0,
            end_us=4_000_000,
        )
        self.assertIn('\\"test\\"', script)


class TestFFmpegAndBatchIntegration(unittest.TestCase):
    def test_cut_modes_and_batch_collisions(self):
        ffmpeg_exe = find_ffmpeg_exe()
        self.assertIsNotNone(ffmpeg_exe, "FFmpeg executable must be available for tests")

        with tempfile.TemporaryDirectory() as tmp:
            sample_mp4 = os.path.join(tmp, "sample.mp4")
            # Generate 6-second synthetic test video with audio
            gen_cmd = [
                ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc=duration=6:size=320x240:rate=15",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                sample_mp4,
            ]
            subprocess.run(gen_cmd, check=True, timeout=30)
            self.assertTrue(os.path.isfile(sample_mp4))

            cutter = UnifiedVideoCutter(engine_mode="ffmpeg")
            self.assertTrue(cutter.is_available())

            # 1. first_n (2s)
            out1 = os.path.join(tmp, "out1.mp4")
            ok1, msg1, _ = cutter.cut_video(sample_mp4, out1, start_seconds=0.0, end_seconds=2.0)
            self.assertTrue(ok1, msg1)
            self.assertGreater(os.path.getsize(out1), 0)

            # 2. range (1s to 3s)
            out2 = os.path.join(tmp, "out2.mp4")
            ok2, msg2, _ = cutter.cut_video(sample_mp4, out2, start_seconds=1.0, end_seconds=3.0)
            self.assertTrue(ok2, msg2)
            self.assertGreater(os.path.getsize(out2), 0)

            # 3. skip_first_n (skip 2s)
            out3 = os.path.join(tmp, "out3.mp4")
            ok3, msg3, _ = cutter.cut_video(sample_mp4, out3, start_seconds=2.0, end_seconds=None)
            self.assertTrue(ok3, msg3)
            self.assertGreater(os.path.getsize(out3), 0)

            # 4. scan_videos skips _kesilenler
            kesilenler_dir = os.path.join(tmp, "_kesilenler")
            os.makedirs(kesilenler_dir, exist_ok=True)
            ignored = os.path.join(kesilenler_dir, "ignored.mp4")
            with open(ignored, "wb") as f:
                f.write(b"123")
            found = scan_videos(tmp, recursive=True)
            self.assertNotIn(os.path.abspath(ignored), found)

            # 5. resolve_safe_output_path prevents overwriting input and collisions
            used = set()
            p1 = resolve_safe_output_path(sample_mp4, tmp, "", used)
            self.assertNotEqual(os.path.normcase(p1), os.path.normcase(sample_mp4))
            p2 = resolve_safe_output_path(sample_mp4, tmp, "", used)
            self.assertNotEqual(os.path.normcase(p1), os.path.normcase(p2))
            p_mkv = resolve_safe_output_path(sample_mp4, tmp, "_kesilmis", used, output_ext=".mkv")
            self.assertTrue(p_mkv.endswith(".mkv"))

            # 6. BatchProcessor run
            batch_out = os.path.join(tmp, "batch_out")
            bp = BatchProcessor(cutter)
            res = bp.process(
                video_files=[sample_mp4],
                output_dir=batch_out,
                use_source_subfolder=False,
                suffix="_kesilmis",
                start_seconds=0.0,
                end_seconds=2.0,
            )
            self.assertEqual(res["total"], 1)
            self.assertEqual(res["success"], 1)
            self.assertEqual(res["errors"], 0)
            self.assertTrue(os.path.isfile(os.path.join(batch_out, "sample_kesilmis.mp4")))

            # 7. video_preview probe and frame extraction
            meta = video_preview.probe_video(sample_mp4, ffmpeg_exe)
            self.assertGreater(meta["duration"], 5.0)
            self.assertEqual(meta["width"], 320)
            self.assertEqual(meta["height"], 240)
            frame = video_preview.extract_frame_bytes(sample_mp4, 1.5, ffmpeg_exe, max_width=320)
            self.assertIsNotNone(frame)
            self.assertTrue(frame.startswith(b"\xff\xd8"))

            # 8. AvidemuxCutter end-to-end (if Avidemux is installed/bundled)
            adm = AvidemuxCutter()
            if adm.is_available():
                auto_cutter = UnifiedVideoCutter(engine_mode="auto")
                self.assertEqual(auto_cutter.get_active_engine_name(), "Avidemux")
                adm_out = os.path.join(tmp, "adm_out.mp4")
                ok_adm, msg_adm, _ = adm.cut_video(sample_mp4, adm_out, start_seconds=0.0, end_seconds=2.0)
                self.assertTrue(ok_adm, msg_adm)
                self.assertGreater(os.path.getsize(adm_out), 0)

            # 9. Multi-segment cut-out on 10s synthetic video (keep 1-3s, 5-6s, 7-9s)
            sample_10s = os.path.join(tmp, "sample10.mp4")
            subprocess.run([
                ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc=duration=10:size=320x240:rate=15",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                "-c:v", "libx264", "-preset", "ultrafast", "-g", "15", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                sample_10s,
            ], check=True, timeout=30)
            kept_segs = time_utils.compute_kept_segments(1.0, 9.0, [(3.0, 5.0), (6.0, 7.0)])
            self.assertEqual(kept_segs, [(1.0, 3.0), (5.0, 6.0), (7.0, 9.0)])

            ff_multi_out = os.path.join(tmp, "ff_multi.mp4")
            ff_cutter = FFmpegCutter(ffmpeg_exe)
            ok_ff_m, msg_ff_m, _ = ff_cutter.cut_video_segments(sample_10s, ff_multi_out, kept_segs)
            self.assertTrue(ok_ff_m, msg_ff_m)
            self.assertGreater(os.path.getsize(ff_multi_out), 0)
            ff_meta = video_preview.probe_video(ff_multi_out, ffmpeg_exe)
            self.assertGreater(ff_meta["duration"], 3.0)
            self.assertLess(ff_meta["duration"], 7.5)

            if adm.is_available():
                adm_multi_out = os.path.join(tmp, "adm_multi.mp4")
                ok_adm_m, msg_adm_m, _ = adm.cut_video_segments(sample_10s, adm_multi_out, kept_segs)
                self.assertTrue(ok_adm_m, msg_adm_m)
                self.assertGreater(os.path.getsize(adm_multi_out), 0)
                adm_meta = video_preview.probe_video(adm_multi_out, ffmpeg_exe)
                self.assertGreaterEqual(adm_meta["duration"], 3.0)
                self.assertLess(adm_meta["duration"], 7.5)

            # 10. Output format change (.mp4 -> .mkv lossless remux)
            mkv_ff_out = os.path.join(tmp, "remux_ff.mkv")
            ok_mkv_ff, msg_mkv_ff, _ = ff_cutter.cut_video(sample_mp4, mkv_ff_out, start_seconds=0.0, end_seconds=2.0)
            self.assertTrue(ok_mkv_ff, msg_mkv_ff)
            self.assertGreater(os.path.getsize(mkv_ff_out), 0)
            if adm.is_available():
                mkv_adm_out = os.path.join(tmp, "remux_adm.mkv")
                ok_mkv_adm, msg_mkv_adm, _ = adm.cut_video(sample_mp4, mkv_adm_out, start_seconds=0.0, end_seconds=2.0)
                self.assertTrue(ok_mkv_adm, msg_mkv_adm)
                self.assertGreater(os.path.getsize(mkv_adm_out), 0)


if __name__ == "__main__":
    unittest.main()
