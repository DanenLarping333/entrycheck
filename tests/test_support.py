import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "entrycheck.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("entrycheck_under_test", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="entrycheck-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "target"
        self.root.mkdir()

    def put(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return target

    def cli(self, *args, cwd=None, env=None):
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(CLI), *map(str, args)],
            cwd=cwd or self.root, env=env, capture_output=True, timeout=20,
        )

    def report(self, *args, expected=0, cwd=None, env=None):
        result = self.cli("--json", *(args or (str(self.root),)), cwd=cwd, env=env)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r", result.stdout)
        value = json.loads(result.stdout)
        self.assertEqual(value["exitCode"], expected)
        return value
