import hashlib
import json
from pathlib import Path
import unittest

from test_support import REPO, Workspace, load_tool

UPSTREAM = REPO / "tests" / "fixtures" / "upstream"
CASES = (
    ("esbuild-package.json", "package.json",
     "9d0bc453f4e791553c4cc2298ba023b409241fd9801e494741666eb0f6051490",
     "npm.lifecycle-command", 1),
    ("flask-pyproject.toml", "pyproject.toml",
     "4a55dd7e69bca85ecba232489bda7f89bb8620dde35e8f5eb08a92f4087d74cb",
     "python.build-backend-declaration", 0),
    ("xarray-tasks.json", ".vscode/tasks.json",
     "1180fcff65685c9da1125c7f148d203d634b86e7211b2f11f5ccfb598b1f9d58",
     "vscode.folder-open-task", 1),
)


class UpstreamTests(Workspace):
    def test_pinned_manifest_hashes_and_relocated_results(self):
        tool = load_tool()
        for filename, destination, expected_hash, rule, exit_code in CASES:
            with self.subTest(source=filename), self.temp_isolated_root():
                body = (UPSTREAM / filename).read_bytes()
                self.assertEqual(hashlib.sha256(body).hexdigest(), expected_hash)
                self.put(destination, body)
                before = hashlib.sha256((self.root / destination).read_bytes()).hexdigest()
                result = tool.scan(str(self.root))
                self.assertEqual(result["exitCode"], exit_code)
                self.assertEqual([item["ruleId"] for item in result["findings"]], [rule])
                self.assertEqual(result["issues"], [])
                self.assertEqual(hashlib.sha256((self.root / destination).read_bytes()).hexdigest(), before)

    def temp_isolated_root(self):
        # Each relocated manifest has all other surfaces absent by construction.
        import contextlib
        import tempfile

        @contextlib.contextmanager
        def isolated():
            old = self.root
            with tempfile.TemporaryDirectory(prefix="entrycheck-upstream-") as name:
                self.root = Path(name)
                try:
                    yield
                finally:
                    self.root = old
        return isolated()

    def test_license_hashes_and_no_executable_fixture_files(self):
        licenses = {
            "esbuild-LICENSE.md": "b40ec5baec7bb34fa5b1c09521fa3cd52d5fad7adafed74932a2010d3612a681",
            "flask-LICENSE.txt": "489a8e1108509ed98a37bb983e11e0f7e1d31f0bd8f99a79c8448e7ff37d07ea",
            "xarray-LICENSE": "c1b9df1275e769f3dbab000d1e457a2d4b0f28eb5da6c77e48dc37eeba202ed7",
        }
        for filename, expected in licenses.items():
            self.assertEqual(hashlib.sha256((UPSTREAM / filename).read_bytes()).hexdigest(), expected)
        files = {path.name for path in UPSTREAM.iterdir() if path.is_file()}
        allowed = {case[0] for case in CASES} | set(licenses) | {"README.md"}
        self.assertTrue(files <= allowed)
        self.assertFalse(any(path.suffix in {".py", ".js", ".cmd", ".ps1", ".sh"}
                             for path in UPSTREAM.iterdir()))


if __name__ == "__main__":
    unittest.main()
