"""Exercise the installer without touching actual agent skill directories."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install_skill.py"
SPEC = importlib.util.spec_from_file_location("installer", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class InstallSkillTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workspace = self.root / "workspace"
        self.dst = self.workspace / ".agents" / "skills" / installer.SKILL_NAME

    def cli(self, *args: str | Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            capture_output=True, text=True, timeout=15, check=False,
        )

    def old_install(self) -> Path:
        self.dst.mkdir(parents=True)
        (self.dst / "SKILL.md").write_text(
            f"---\nname: {installer.SKILL_NAME}\n---\nPrevious version\n", encoding="utf-8"
        )
        old = self.dst / "local-edit.txt"
        old.write_text("keep me", encoding="utf-8")
        return old

    def test_custom_existing_tree_is_refused_before_any_other_install(self) -> None:
        custom = self.root / "shared"
        (custom / "subdir").mkdir(parents=True)
        existing = custom / "subdir" / "keep.txt"
        existing.write_text("unrelated", encoding="utf-8")
        result = self.cli("--workspace", self.workspace, "--dest", custom)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Custom destination already exists", result.stderr)
        self.assertEqual(existing.read_text(encoding="utf-8"), "unrelated")
        self.assertFalse(self.workspace.exists())

    def test_even_empty_custom_directory_is_refused(self) -> None:
        dest = self.root / "empty"
        dest.mkdir()
        self.assertNotEqual(self.cli("--dest", dest).returncode, 0)
        self.assertEqual(list(dest.iterdir()), [])

    def test_new_custom_directory_and_dry_run(self) -> None:
        dest = self.root / "parent" / "new"
        dry_run = self.cli("--dest", dest, "--dry-run")
        self.assertEqual(dry_run.returncode, 0, dry_run.stderr)
        self.assertFalse(dest.parent.exists())
        result = self.cli("--dest", dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        for original in installer.SKILL_SRC.rglob("*"):
            if original.is_file():
                self.assertEqual(
                    original.read_bytes(),
                    (dest / original.relative_to(installer.SKILL_SRC)).read_bytes(),
                )

    def test_named_destination_rejects_unrecognized_directory(self) -> None:
        self.dst.mkdir(parents=True)
        existing = self.dst / "another.txt"
        existing.write_text("different skill", encoding="utf-8")
        result = self.cli("--workspace", self.workspace)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a recognized", result.stderr)
        self.assertEqual(existing.read_text(encoding="utf-8"), "different skill")

    def test_named_update_keeps_previous_version(self) -> None:
        old = self.old_install()
        result = self.cli("--workspace", self.workspace)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[backup]", result.stdout)
        self.assertEqual(
            (self.dst / "SKILL.md").read_bytes(), (installer.SKILL_SRC / "SKILL.md").read_bytes()
        )
        self.assertFalse(old.exists())
        backups = list(self.dst.parent.glob(f".{installer.SKILL_NAME}-backup-*/previous"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / old.name).read_text(encoding="utf-8"), "keep me")

    def test_refuses_custom_symlink_without_following_it(self) -> None:
        target = self.root / "actual"
        target.mkdir()
        link = self.root / "link"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Cannot create directory link: {exc}")
        result = self.cli("--dest", link)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing linked destination", result.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(list(target.iterdir()), [])

    def test_copy_failure_leaves_existing_installation(self) -> None:
        old = self.old_install()
        with patch.object(installer.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                installer.install_to(self.dst, allow_update=True)
        self.assertEqual(old.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(list(self.dst.parent.iterdir()), [self.dst])

    def test_checksum_failure_leaves_existing_installation(self) -> None:
        old = self.old_install()
        real_sha256 = installer.sha256

        def changed_hash(path: Path) -> str:
            return "wrong" if self.root in path.parents else real_sha256(path)

        with patch.object(installer, "sha256", side_effect=changed_hash):
            with self.assertRaisesRegex(ValueError, "Hash mismatch"):
                installer.install_to(self.dst, allow_update=True)
        self.assertEqual(old.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(list(self.dst.parent.iterdir()), [self.dst])

    def test_failed_final_move_restores_previous_installation(self) -> None:
        old = self.old_install()
        real_rename = Path.rename

        def fail_publish(path: Path, destination: Path) -> Path:
            if path.name == "new" and destination == self.dst:
                raise OSError("cannot publish")
            return real_rename(path, destination)

        with patch.object(Path, "rename", fail_publish):
            with self.assertRaisesRegex(OSError, "cannot publish"):
                installer.install_to(self.dst, allow_update=True)
        self.assertEqual(old.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(list(self.dst.parent.iterdir()), [self.dst])


if __name__ == "__main__":
    unittest.main()
