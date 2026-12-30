"""Install only into temporary roots. No real user skill directory is touched."""
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("suite_installer", ROOT / "installer.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.project = self.base / "paper 项目"
        self.project.mkdir()
        self.target, = installer.destinations("project", str(self.project))
        self.old = self.target / installer.NAMES[0]
        self.files = self.base / "src"
        for name in installer.NAMES:
            (self.files / name).mkdir(parents=True)
            (self.files / name / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: sample\n---\n# OK\n", encoding="utf-8")
        p = patch.object(installer, "SOURCE", self.files)
        p.start()
        self.addCleanup(p.stop)
        self.stream = io.StringIO()

    def install(self, targets=None, **kw):
        with redirect_stdout(self.stream):
            return installer.install(targets or [self.target], **kw)

    def test_preview_does_not_create_dirs_or_change_files(self):
        self.install(dry_run=True)
        self.assertIn("+ SKILL.md", self.stream.getvalue())
        self.assertFalse(self.target.parent.exists())
        self.old.mkdir(parents=True)
        (self.old / "SKILL.md").write_text("mine")
        (self.old / "notes.md").write_text("notes")
        self.install(dry_run=True)
        self.assertIn("~ SKILL.md", self.stream.getvalue())
        self.assertIn("- notes.md", self.stream.getvalue())
        self.assertEqual((self.old / "SKILL.md").read_text(), "mine")

    def test_restore_and_repeat_is_safe(self):
        self.old.mkdir(parents=True)
        (self.old / "local.md").write_text("custom")
        (self.target / "other").mkdir()
        token = self.install()
        self.assertIsNone(self.install())
        self.assertTrue((self.old / "SKILL.md").is_file())
        self.install(restore=token, dry_run=True)
        self.assertFalse((self.old / "local.md").exists())
        undo = self.install(restore=token)
        self.assertEqual((self.old / "local.md").read_text(), "custom")
        self.assertEqual(set(self.target.iterdir()), {self.old, self.target / "other"})
        self.install(restore=undo)
        self.assertTrue((self.old / "SKILL.md").exists())

    def test_reject_modified_backup_and_unsafe_id(self):
        self.old.mkdir(parents=True)
        (self.old / "notes").write_text("original")
        token = self.install()
        notes = self.target.parent / installer.BACKUPS / token / "old" / self.old.name / "notes"
        notes.write_text("changed")
        for value in [token, "../escape", "", " "]:
            with self.assertRaises(ValueError):
                self.install(restore=value)
        self.assertTrue((self.old / "SKILL.md").exists())

    def test_validate_sources_before_mutation(self):
        (self.files / installer.NAMES[-1] / "SKILL.md").write_text("broken")
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.target.exists())

    def test_both_targets_roll_back_on_switch_failure(self):
        self.old.mkdir(parents=True)
        (self.old / "notes").write_text("custom")
        second = self.base / "agent" / "skills"
        directory = second / installer.NAMES[0]
        directory.mkdir(parents=True)
        (directory / "other").write_text("saved")
        rename = Path.rename

        def fail_once(path, dst):
            if path.parent.name == "stage" and dst == directory:
                raise OSError("fake failure after backup")
            return rename(path, dst)

        with patch.object(Path, "rename", fail_once), self.assertRaises(OSError):
            self.install([self.target, second])
        self.assertEqual((self.old / "notes").read_text(), "custom")
        self.assertEqual((directory / "other").read_text(), "saved")
        self.assertEqual(set(self.target.iterdir()), {self.old})

    def test_no_project_fallback_to_home(self):
        for target, project in [('project', ''), ('both', ''), ('codex', str(self.project)), ('project', str(self.base/'missing'))]:
            with self.assertRaises(ValueError):
                installer.destinations(target, project)

    def test_windows_wrapper(self):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if not shell:
            self.skipTest("No PowerShell here")
        result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1"),
                                 "-Target", "project", "-ProjectDir", str(self.project),
                                 "-DryRun", "-Python", sys.executable],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"Dry run", result.stdout)
        self.assertFalse(self.target.exists())

    def test_bash_wrapper(self):
        shell = shutil.which("bash")
        if os.name == 'nt':
            shell = shutil.which("bash", path=str(Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Git" / "bin"))
        if not shell:
            self.skipTest("No Bash here")
        result = subprocess.run([shell, "install.sh", "--target", "project", "--project-dir",
                                 self.project.as_posix(), "--dry-run"], cwd=ROOT, capture_output=True,
                                env=dict(os.environ, PYTHON=Path(sys.executable).as_posix()))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"Dry run", result.stdout)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
