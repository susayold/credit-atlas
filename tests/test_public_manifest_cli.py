"""CLI contract for generating and checking the public release inventory."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PublicManifestCLI(unittest.TestCase):
    def test_check_never_creates_or_repairs_the_evidence(self):
        script = Path(__file__).resolve().parents[1] / "scripts/build_public_file_manifest.py"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "scripts").mkdir()
            shutil.copyfile(script, root / "scripts" / script.name)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            source = root / "sample.txt"
            source.write_text("first\n", encoding="utf-8")
            manifest = root / "PUBLIC_FILE_MANIFEST.json"

            def run(*args):
                return subprocess.run([sys.executable, str(root / "scripts" / script.name), *args],
                                      cwd=root, capture_output=True, text=True)

            self.assertEqual(run("--check").returncode, 1)
            self.assertFalse(manifest.exists())
            self.assertEqual(run().returncode, 0)
            before = manifest.read_bytes()
            self.assertEqual(run("--check").returncode, 0)
            source.write_text("changed\n", encoding="utf-8")
            result = run("--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("stale", result.stderr)
            self.assertEqual(manifest.read_bytes(), before)
            self.assertEqual(run().returncode, 0)
            self.assertEqual(run("--check").returncode, 0)
