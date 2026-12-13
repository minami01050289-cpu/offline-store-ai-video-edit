import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/edit_kit"))
import cc_captions as captions


class CaptionProfileTests(unittest.TestCase):
    def setUp(self):
        self.args = Namespace(caption_profile=None, primary_name=None, secondary_name=None,
                              primary_style_json=None, secondary_style_json=None)

    def test_defaults_and_template(self):
        primary, secondary = captions.dual_track_settings(self.args)
        self.assertEqual((primary[0], secondary[0]), ("Host_Primary", "Guest_Secondary"))
        self.args.caption_profile = ROOT / "profiles/offline-store-template/caption-style.json"
        staff, guest = captions.dual_track_settings(self.args)
        self.assertEqual((staff[0], guest[0]), ("Host_Staff", "Guest_Customer"))
        self.assertEqual((staff[1], guest[1]), (primary[1], secondary[1]))

    def test_overrides_and_invalid_input(self):
        self.args.caption_profile = ROOT / "profiles/offline-store-template/caption-style.json"
        self.args.primary_name = "Speaker"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "style.json"
            path.write_text('{"fontWeight": 500}', encoding="utf-8")
            self.args.primary_style_json = path
            self.assertEqual(captions.dual_track_settings(self.args)[0], ("Speaker", {"fontWeight": 500}))
            self.args.secondary_name = "Speaker"
            with self.assertRaises(ValueError):
                captions.dual_track_settings(self.args)
            self.args.secondary_name = None
            self.args.caption_profile = path
            with self.assertRaises(ValueError):
                captions.dual_track_settings(self.args)

    def test_track_matching(self):
        tracks = [{"trackId": "b", "name": "Host 2"}, {"trackId": "a", "name": "Host"}]
        self.assertEqual(captions.imported_track_id(tracks, "Host"), "a")
        self.assertEqual(captions.imported_track_id(tracks, "2"), "b")
        with self.assertRaises(ValueError):
            captions.imported_track_id(tracks, "Hos")

    def test_numeric_symbols_and_sentence_punctuation(self):
        prefix = "1\n00:00:00,000 --> 00:00:01,000\n"
        for text in ("12.75%", "3‰", "1/4", "2-4天", "+20°", "¥9.90", "3×2"):
            self.assertEqual(captions.parse_and_validate_srt(prefix + text)[0][2], text)
        for text in ("结束.", "1.2.", "好了。", "“引号”", "多 个", "空\t格", "隐\u200b藏"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "punctuation"):
                captions.parse_and_validate_srt(prefix + text)
        captions.parse_and_validate_srt(prefix + "好了。", allow_punctuation=True)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            captions.parse_and_validate_srt(prefix + "12.75%", max_chars=5)
