"""Offline checks for the exact Python preparation code shipped in the installer."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ForumDesignPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch = self.root / "design.patch"
        subprocess.run(["git", "-C", str(ROOT), "-c", "core.autocrlf=false", "diff",
                        "--output=" + str(self.patch), "d365cd4^", "d365cd4", "--",
                        "static/css/app.css", "static/css/navigation.css", "static/forum/forum.css"], check=True)
        script = (ROOT / "deploy/portal-design-install.sh").read_text()
        self.code = script.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        self.before = self.root / "before.css"
        self.after = self.root / "after.css"

    def prepare(self, source, success=True):
        self.before.write_bytes(source)
        result = subprocess.run([sys.executable, "-c", self.code, str(self.patch),
                                 str(self.before), str(self.after)], capture_output=True)
        self.assertEqual(result.returncode == 0, success, result.stderr.decode())
        return self.after.read_bytes() if success else b""

    def source(self, revision):
        return subprocess.check_output(["git", "-C", str(ROOT), "show", revision + ":static/forum/forum.css"])

    def test_current_base_matches_target(self):
        self.assertEqual(self.prepare(self.source("d365cd4^")), self.source("d365cd4"))

    def test_old_forum_and_custom_rules_are_preserved(self):
        source = self.source("19f2773") + b"\n.custom-server-rule {color:red;}\n"
        output = self.prepare(source)
        self.assertTrue(output.startswith(source))
        self.assertEqual(output.count(b"/* Portal design language */"), 1)

    def test_repeat_is_unchanged(self):
        first = self.prepare(self.source("19f2773"))
        self.assertEqual(self.prepare(first), first)

    def test_divergent_design_is_rejected(self):
        self.prepare(self.source("d365cd4") + b"/* conflicting later change */", success=False)

    def test_crlf_preserves_existing_bytes(self):
        source = self.source("19f2773").replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertTrue(self.prepare(source).startswith(source))


if __name__ == "__main__":
    unittest.main()
