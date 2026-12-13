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
